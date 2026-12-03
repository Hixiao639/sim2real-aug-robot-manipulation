"""Isaac共用资源门禁；只读他人进程，停止权限仅限本模块新建进程组。"""
import contextlib
from concurrent.futures import ThreadPoolExecutor
import fcntl
import json
import math
import os
from pathlib import Path
import pwd
import re
import signal
import stat
import secrets
import subprocess
import time
import xml.etree.ElementTree as ET

LOCK_PATH = Path('/home/qzong/experiments/.kinchaku-isaac-gpu.lock')
DESKTOP_EXES = {'/usr/lib/xorg/Xorg', '/usr/bin/gnome-shell'}
MIN_AVAILABLE = 60 * 1024**3
CURRENT_LOCK = None


class GuardDenied(RuntimeError):
    pass


class ProjectLock:
    """固定锁inode；不删除锁文件，避免多个inode造成并行。"""
    def __init__(self, path=LOCK_PATH):
        self.path = Path(path)
        self.fd = None

    def __enter__(self):
        global CURRENT_LOCK
        self.fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            os.close(self.fd)
            self.fd = None
            raise GuardDenied('project_gpu_lock_busy') from error
        CURRENT_LOCK = self
        return self

    def __exit__(self, *args):
        global CURRENT_LOCK
        CURRENT_LOCK = None
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def proc_identity(pid):
    result = {'pid': int(pid), 'uid': None, 'owner': None, 'exe': None, 'pgid': None}
    try:
        base = Path('/proc') / str(pid)
        result['proc_status_raw'] = (base / 'status').read_text()
        result['proc_stat_raw'] = (base / 'stat').read_text()
        result['start_time_ticks'] = int(result['proc_stat_raw'].rsplit(')', 1)[1].split()[19])
        result['cgroup'] = (base / 'cgroup').read_text().strip()
        result['proc_cmdline'] = (base / 'cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace')
        uid = base.stat().st_uid
        effective_uid = int(next(line for line in result['proc_status_raw'].splitlines() if line.startswith('Uid:')).split()[2])
        if effective_uid != uid:
            raise ValueError('proc directory/status UID mismatch')
        result.update(uid=uid, owner=pwd.getpwuid(uid).pw_name, pgid=os.getpgid(int(pid)))
        try:
            result['exe'] = os.readlink(base / 'exe')
        except PermissionError as error:
            result['exe_read_error'] = str(error)
        if int((base / 'stat').read_text().rsplit(')', 1)[1].split()[19]) != result['start_time_ticks']:
            raise ValueError('PID reused during identity read')
    except (OSError, KeyError, ValueError) as error:
        result['identity_error'] = type(error).__name__ + ':' + str(error)
    return result


def collect_snapshot(output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    result = {'time_unix': time.time(), 'errors': [], 'gpus': []}
    commands = {'uptime': ['uptime'], 'free': ['free', '-g'],
                'nvidia': ['nvidia-smi'], 'gpu_xml': ['nvidia-smi', '-q', '-x'],
                'pmon': ['nvidia-smi', 'pmon', '-c', '1'],
                'ps': ['ps', '-eo', 'user:24,uid,pid,pcpu,pmem,comm', '--sort=-pcpu']}
    raw = {}
    def read_command(item):
        name, command = item
        try:
            run = subprocess.run(command, capture_output=True, text=True, timeout=4)
            return name, run.stdout, run.stderr, run.returncode
        except (OSError, subprocess.TimeoutExpired) as error:
            return name, '', type(error).__name__, -1
    with ThreadPoolExecutor(max_workers=len(commands)) as pool:
        for name, stdout, stderr, code in pool.map(read_command, commands.items()):
            raw[name] = stdout
            (output / (name + '.log')).write_text(stdout + stderr)
            if code and name != 'pmon':
                result['errors'].append(name + ':exit=' + str(code))
    try:
        mem = Path('/proc/meminfo').read_text()
        (output / 'meminfo.log').write_text(mem)
        fields = dict(line.split(':', 1) for line in mem.splitlines())
        result['mem_available_bytes'] = int(fields['MemAvailable'].split()[0]) * 1024
        result['load1'] = os.getloadavg()[0]
        for gpu in ET.fromstring(raw['gpu_xml']).findall('gpu'):
            processes = []
            for proc in gpu.findall('processes/process_info'):
                identity = proc_identity(proc.findtext('pid'))
                identity.update(type=proc.findtext('type'), reported_exe=proc.findtext('process_name'),
                                used_memory=proc.findtext('used_memory'))
                processes.append(identity)
            result['gpus'].append({'id': gpu.get('id'), 'util': float(gpu.findtext('utilization/gpu_util').split()[0]), 'processes': processes})
        if not result['gpus']:
            result['errors'].append('no_gpu_telemetry')
    except (OSError, ValueError, KeyError, AttributeError, ET.ParseError) as error:
        result['errors'].append('parse:' + type(error).__name__)
    result['finished_time_unix'] = time.time()
    result['collection_elapsed_s'] = result['finished_time_unix'] - result['time_unix']
    (output / 'snapshot.json').write_text(json.dumps(result, indent=2))
    return result


def verified_desktop(proc):
    path = proc.get('reported_exe')
    if type(proc.get('pid')) is not int or type(proc.get('pgid')) is not int:
        return False
    if proc.get('type') != 'G' or path not in DESKTOP_EXES:
        return False
    if proc.get('uid') != 20002 or proc.get('owner') != 'insouciant' or not isinstance(proc.get('start_time_ticks'), int):
        return False
    if proc.get('identity_error') or proc.get('proc_cmdline', '').split()[:1] != [path]:
        return False
    if proc.get('exe') is not None and proc['exe'] != path:
        return False
    group = proc.get('cgroup', '')
    if path == '/usr/lib/xorg/Xorg':
        return bool(re.fullmatch(r'0::/user.slice/user-20002.slice/session-\d+\.scope', group))
    return group == '0::/user.slice/user-20002.slice/user@20002.service/session.slice/org.gnome.Shell@x11.service'


def desktop_identities(snapshot):
    return sorted((p['pid'], p['start_time_ticks'], p['uid'], p['reported_exe'])
                  for gpu in snapshot.get('gpus', []) for p in gpu['processes'] if verified_desktop(p))


def evaluate(snapshot, owned_pgid=None):
    """无其他计算共享安排；未知身份/类型不豁免，自身运行高利用率不拒绝。"""
    reasons = list(snapshot.get('errors', []))
    memory = snapshot.get('mem_available_bytes')
    load = snapshot.get('load1')
    if not isinstance(memory, int) or memory < MIN_AVAILABLE:
        reasons.append('available_memory_below_60GiB_or_unknown')
    if not isinstance(load, (int, float)) or not math.isfinite(load):
        reasons.append('load_unknown')
    elif load > 8:
        reasons.append('load_above_8')
    if not snapshot.get('gpus'):
        reasons.append('gpu_telemetry_missing')
    for gpu in snapshot.get('gpus', []):
        util = gpu.get('util')
        if not isinstance(util, (int, float)) or not math.isfinite(util):
            reasons.append('gpu_util_unknown')
        elif owned_pgid is None and util > 20:
            reasons.append('admission_gpu_above_20')
        for proc in gpu.get('processes', []):
            if verified_desktop(proc):
                continue
            known = (type(proc.get('uid')) is int and bool(proc.get('owner')) and
                     bool(proc.get('exe')) and proc.get('pgid') is not None and not proc.get('identity_error'))
            if proc.get('type') not in ('G', 'C', 'C+G', 'M+C'):
                reasons.append('unknown_process_type:' + str(proc.get('pid')))
                continue
            if not known:
                reasons.append('unknown_process_identity:' + str(proc.get('pid')))
                continue
            if owned_pgid is not None and proc['pgid'] == owned_pgid and proc['uid'] == os.getuid():
                continue
            reasons.append('external_gpu_process_without_sharing:' + str(proc.get('pid')))
    return reasons


def admit(output, samples=3, interval=5, collector=collect_snapshot):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    snapshots = []
    identities = None
    for index in range(samples):
        snapshot = collector(output / ('sample_%02d' % index))
        snapshots.append(snapshot)
        reasons = evaluate(snapshot)
        current = desktop_identities(snapshot)
        if identities is not None and current != identities:
            reasons.append("desktop_identity_changed_between_samples")
        identities = current
        if reasons:
            (output / 'NOT_RUN.json').write_text(json.dumps({'reasons': reasons, 'samples': len(snapshots), 'simulation_exit_code': None}, indent=2))
            raise GuardDenied(';'.join(reasons))
        if index + 1 < samples:
            time.sleep(interval)
    return snapshots


def require_owned_guard(expected_lock=LOCK_PATH):
    """子入口先调用：继承pipe消息+真实父子/组+实际锁fd，拒绝仅env标志。"""
    try:
        read_fd = int(os.environ['KINCHAKU_GUARD_PIPE'])
        lock_fd = int(os.environ['KINCHAKU_GUARD_LOCK_FD'])
        if not stat.S_ISFIFO(os.fstat(read_fd).st_mode):
            raise GuardDenied('guard channel not a pipe')
        import select
        if not select.select([read_fd], [], [], 5)[0]:
            raise GuardDenied('guard handshake timeout')
        message = json.loads(os.read(read_fd, 4096))
        os.close(read_fd)
        if (message['parent_pid'] != os.getppid() or message['child_pid'] != os.getpid()
                or os.getpgid(0) != os.getpid() or message['nonce'] != os.environ['KINCHAKU_GUARD_NONCE']):
            raise GuardDenied('guard process identity mismatch')
        actual, expected = os.fstat(lock_fd), os.stat(expected_lock, follow_symlinks=False)
        if not stat.S_ISREG(actual.st_mode) or (actual.st_dev, actual.st_ino) != (expected.st_dev, expected.st_ino):
            raise GuardDenied('guard lock inode mismatch')
        probe = os.open(expected_lock, os.O_RDWR | os.O_NOFOLLOW)
        try:
            try:
                fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return message
            raise GuardDenied('guard lock is not held')
        finally:
            os.close(probe)
    except (KeyError, ValueError, OSError) as error:
        raise GuardDenied('missing/invalid owned guard authorization') from error


def owned_groups(session_id):
    """仅枚举本launcher新建session、当前UID内非僵尸成员的进程组。"""
    groups = set()
    for path in Path('/proc').glob('[0-9]*'):
        try:
            if path.stat().st_uid != os.getuid():
                continue
            tail = (path / 'stat').read_text().rsplit(')', 1)[1].split()
            if tail[0] != 'Z' and int(tail[3]) == session_id:
                groups.add(int(tail[2]))
        except (OSError, ValueError, IndexError):
            continue
    return groups


def stop_owned(child):
    for sig, wait in ((signal.SIGTERM, 5), (signal.SIGKILL, 2)):
        groups = owned_groups(child.pid)
        if child.poll() is None:
            groups.add(child.pid)
        for group in groups:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(group, sig)
        until = time.monotonic() + wait
        while owned_groups(child.pid) and time.monotonic() < until:
            time.sleep(.05)
        if not owned_groups(child.pid):
            break
    child.wait(timeout=2)
    return sorted(owned_groups(child.pid))


def owned_identity_key(proc: dict, child_pid: int) -> tuple | None:
    """只识别本launcher组长的/proc原始身份；不按名称推断所有权。"""
    try:
        raw = proc["proc_stat_raw"]
        tail = raw.rsplit(")", 1)[1].split()
        status = dict(line.split(":", 1) for line in proc["proc_status_raw"].splitlines() if ":" in line)
        if (proc["pid"] != child_pid or int(raw.split("(", 1)[0]) != child_pid
                or int(tail[2]) != child_pid or int(tail[3]) != child_pid
                or proc["pgid"] != child_pid or proc["uid"] != os.getuid()
                or any(int(value) != os.getuid() for value in status["Uid"].split())
                or int(status["Pid"]) != child_pid
                or int(tail[19]) != proc["start_time_ticks"]
                or not proc.get("owner") or not proc.get("cgroup")):
            return None
        return (child_pid, proc["start_time_ticks"], proc["uid"], proc["owner"],
                child_pid, int(tail[3]), proc["cgroup"])
    except (KeyError, ValueError, IndexError, TypeError):
        return None


def reconcile_exited_owned(snapshot: dict, child_pid: int, child_exit: int | None,
                           prior: dict | None) -> tuple:
    """仅排除已验证组长的终态GPU陈旧条目；原始snapshot保留不改。"""
    excluded = []
    prior_key = owned_identity_key(prior, child_pid) if prior else None
    view = dict(snapshot, gpus=[])
    for gpu in snapshot.get("gpus", []):
        retained = []
        for proc in gpu.get("processes", []):
            terminal = ("State:\tZ" in proc.get("proc_status_raw", "") and
                        proc.get("proc_stat_raw", "").rsplit(")", 1)[-1].split()[:1] == ["Z"])
            error = proc.get("identity_error", "")
            exe_missing = (proc.get("exe") is None and error.startswith("FileNotFoundError:")
                           and ("/proc/%d/exe" % child_pid) in error)
            if (child_exit is not None and prior_key is not None
                    and prior.get("exe") and not prior.get("identity_error")
                    and proc.get("type") in ("G", "C", "C+G", "M+C")
                    and proc.get("type") == prior.get("type")
                    and owned_identity_key(proc, child_pid) == prior_key
                    and terminal and exe_missing):
                excluded.append({"pid": child_pid, "identity_key": prior_key,
                                 "child_exit_code": child_exit,
                                 "reason": "verified_owned_leader_zombie_after_exit"})
            else:
                retained.append(proc)
        view["gpus"].append(dict(gpu, processes=retained))
    return view, excluded


def run_owned(command, output, *, env=None, cwd=None, wall_seconds=1200,
              interval=5, collector=collect_snapshot):
    """调用者持有ProjectLock；完整session清理后才允许释放锁。"""
    if not math.isfinite(wall_seconds) or wall_seconds <= 0 or interval <= 0:
        raise ValueError('positive finite time limits required')
    if CURRENT_LOCK is None or CURRENT_LOCK.fd is None:
        raise GuardDenied('run_owned requires active ProjectLock')
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    desktop_baseline = None
    prior_owned = None
    record = {'command': command, 'status': 'running', 'started_unix': time.time(), 'wall_seconds': wall_seconds}
    child = None
    stop_reasons = []
    code = 75
    with (output / 'process.log').open('w') as log:
        try:
            read_fd, write_fd = os.pipe()
            nonce = secrets.token_hex(32)
            child_env = dict(os.environ if env is None else env)
            child_env.update(KINCHAKU_GUARD_PIPE=str(read_fd), KINCHAKU_GUARD_LOCK_FD=str(CURRENT_LOCK.fd), KINCHAKU_GUARD_NONCE=nonce)
            try:
                child = subprocess.Popen(command, stdout=log, stderr=log, env=child_env, cwd=cwd,
                                         start_new_session=True, pass_fds=(read_fd, CURRENT_LOCK.fd))
                os.write(write_fd, json.dumps({'parent_pid': os.getpid(), 'child_pid': child.pid, 'nonce': nonce}).encode())
            finally:
                os.close(read_fd)
                os.close(write_fd)
            record['owned_pgid'] = child.pid
            (output / 'run.json').write_text(json.dumps(record, indent=2))
            index = 0
            while child.poll() is None:
                if time.monotonic() - started >= wall_seconds:
                    stop_reasons = ['wall_timeout']
                    break
                sampled_at = time.monotonic()
                snapshot = collector(output / ('monitor_%05d' % index))
                view, reconciled = reconcile_exited_owned(snapshot, child.pid, child.poll(), prior_owned)
                if reconciled:
                    record.setdefault("exited_owned_identity_reconciliations", []).append(
                        {"monitor_index": index, "entries": reconciled})
                stop_reasons = evaluate(view, owned_pgid=child.pid)
                for gpu in snapshot.get("gpus", []):
                    for proc in gpu.get("processes", []):
                        if (owned_identity_key(proc, child.pid) is not None
                                and proc.get("exe") and not proc.get("identity_error")
                                and proc.get("type") in ("G", "C", "C+G", "M+C")):
                            prior_owned = dict(proc)
                current = desktop_identities(snapshot)
                if desktop_baseline is not None and current != desktop_baseline:
                    stop_reasons.append("desktop_identity_changed_during_run")
                desktop_baseline = current
                index += 1
                if stop_reasons:
                    break
                try:
                    child.wait(timeout=min(max(.001, interval-(time.monotonic()-sampled_at)), max(.001, wall_seconds-(time.monotonic()-started))))
                except subprocess.TimeoutExpired:
                    pass
            if not stop_reasons and owned_groups(child.pid):
                record['post_leader_groups'] = sorted(owned_groups(child.pid))
                record['post_leader_members'] = []
                for path in Path('/proc').glob('[0-9]*'):
                    try:
                        if path.stat().st_uid == os.getuid() and os.getsid(int(path.name)) == child.pid:
                            record['post_leader_members'].append(proc_identity(int(path.name)))
                    except (OSError, ValueError):
                        continue
                # 官方辅助进程可在主进程退出后收尾；锁仍持有，最多5秒且不延长总预算。
                until = min(started + wall_seconds, time.monotonic() + 5)
                while owned_groups(child.pid) and time.monotonic() < until:
                    time.sleep(.05)
                record['post_leader_grace_remaining'] = sorted(owned_groups(child.pid))
                if record['post_leader_grace_remaining']:
                    stop_reasons = ['owned_descendants_after_leader_exit']
            code = 124 if 'wall_timeout' in stop_reasons else (75 if stop_reasons else child.returncode)
        except BaseException as error:
            stop_reasons = ['launcher_or_monitor_exception:' + type(error).__name__]
            code = 130 if isinstance(error, KeyboardInterrupt) else 75
        finally:
            remaining = stop_owned(child) if child is not None else []
            record.update(status='partial' if stop_reasons else 'exited', reasons=stop_reasons,
                          child_exit_code=child.returncode if child else None, wrapper_exit_code=code,
                          remaining_owned_groups=remaining, finished_unix=time.time(),
                          elapsed_wall_s=time.monotonic()-started)
            (output / 'run.json').write_text(json.dumps(record, indent=2))
            if remaining:
                raise GuardDenied('owned groups remain; external intervention required')
    return code
