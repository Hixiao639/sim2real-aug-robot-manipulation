"""原规格重载场景参考验证；不包含也不宣称 PiPER-X 操作成功。"""
import csv
import datetime
import hashlib
import json
import os
import subprocess
from pathlib import Path

import numpy as np

from loading_acceptance import resources

HERE = Path(__file__).resolve().parent
SCENE = Path.home() / 'experiments/P1-05-scenes-20261119/heavy_workcell.usda'
ROOT = Path.home() / 'experiments/P1-05-scenes-20261119/heavy-reference'
DT = 1 / 120


def run(app, folder: Path) -> dict:
    import omni.usd
    from isaacsim.core.api import World
    from isaacsim.core.prims import RigidPrim

    omni.usd.get_context().open_stage(str(SCENE))
    app.update()
    world = World(
        stage_units_in_meters=1.0,
        physics_dt=DT,
        rendering_dt=DT,
        physics_prim_path='/World/PhysicsScene',
    )
    box = world.scene.add(RigidPrim(
        '/World/Reference/Box',
        name='reference_box',
        contact_filter_prim_paths_expr=['/World/Floor'],
    ))
    tote = world.scene.add(RigidPrim(
        '/World/Reference/Tote',
        name='reference_tote',
        contact_filter_prim_paths_expr=['/World/Reference/Shelf/Shelf1'],
    ))
    world.reset()
    box_start = box.get_world_poses()[0][0].copy()
    tote_start = tote.get_world_poses()[0][0].copy()
    rows = []
    for step in range(600):
        world.step(render=False)
        box_position = box.get_world_poses()[0][0]
        tote_position = tote.get_world_poses()[0][0]
        box_velocity = box.get_linear_velocities()[0]
        tote_velocity = tote.get_linear_velocities()[0]
        box_contact = float(np.linalg.norm(box.get_contact_force_matrix(dt=DT)))
        tote_contact = float(np.linalg.norm(tote.get_contact_force_matrix(dt=DT)))
        rows.append([
            step, step * DT,
            *box_position, *box_velocity, box_contact,
            *tote_position, *tote_velocity, tote_contact,
        ])
    with (folder / 'trace.csv').open('w') as stream:
        writer = csv.writer(stream)
        writer.writerow(
            'step time_s box_x box_y box_z box_vx box_vy box_vz box_contact_N '
            'tote_x tote_y tote_z tote_vx tote_vy tote_vz tote_contact_N'.split()
        )
        writer.writerows(rows)

    final = np.asarray(rows[-1], dtype=float)
    box_final = final[2:5]
    box_final_speed = float(np.linalg.norm(final[5:8]))
    box_contact = float(final[8])
    tote_final = final[9:12]
    tote_final_speed = float(np.linalg.norm(final[12:15]))
    tote_contact = float(final[15])
    metrics = {
        'duration_s': 600 * DT,
        'box_mass_kg': 10.0,
        'box_shift_mm': float(np.linalg.norm(box_final - box_start) * 1000),
        'box_final_speed_m_s': box_final_speed,
        'box_support_contact_N': box_contact,
        'tote_mass_kg': 12.0,
        'tote_settle_drop_mm': float((tote_start[2] - tote_final[2]) * 1000),
        'tote_final_speed_m_s': tote_final_speed,
        'tote_support_contact_N': tote_contact,
    }
    checks = {
        'box_stable_on_floor': (
            metrics['box_shift_mm'] <= 10
            and box_final_speed <= .01
            and box_contact > 0
        ),
        'tote_settled_on_shelf': (
            20 <= metrics['tote_settle_drop_mm'] <= 50
            and tote_final_speed <= .01
            and tote_contact > 0
        ),
        'reference_scope_only': True,
    }
    return {
        'metrics': metrics,
        'checks': {key: bool(value) for key, value in checks.items()},
        'outcome': (
            'REFERENCE_SCENE_PHYSICS_PASS'
            if all(checks.values()) else 'FAIL'
        ),
        'claim': 'original_scale_scene_reference_only_not_piper_operation',
        'note': '仅验证场景、质量、接触与记录管线；未执行机器人搬运。',
    }


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    folder = ROOT / datetime.datetime.now(
        datetime.timezone.utc
    ).strftime('trial-%Y%m%dT%H%M%S%fZ')
    folder.mkdir()
    meta = {
        'scene_sha256': hashlib.sha256(SCENE.read_bytes()).hexdigest(),
        'validator_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'git': subprocess.check_output(
            ['git', '-C', str(HERE), 'rev-parse', 'HEAD'], text=True
        ).strip(),
        'physics_dt': DT,
        'steps': 0,
    }

    def save(**values) -> None:
        (folder / 'result.json').write_text(json.dumps(
            meta | values, ensure_ascii=False, indent=2
        ))

    reasons = resources(folder)
    if reasons:
        save(outcome='NOT_RUN', reasons=reasons)
        print('NOT_RUN', folder, *reasons)
        raise SystemExit(75)
    os.environ.setdefault('OMNI_KIT_ACCEPT_EULA', 'YES')
    from isaacsim import SimulationApp
    save(outcome='STARTING')
    app = SimulationApp({'headless': True})
    try:
        from build_heavy_scene import check
        check(SCENE)
        result = run(app, folder)
        save(**result, steps=600)
        print(result['outcome'], folder)
        if result['outcome'] == 'FAIL':
            raise SystemExit(1)
    except Exception as exc:
        save(outcome='ERROR', error=type(exc).__name__ + ': ' + str(exc))
        raise
    finally:
        app.close()


if __name__ == '__main__':
    main()
