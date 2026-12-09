# Grok Build → GitHub 同步

目标公开仓库：https://github.com/Hixiao639/sim2real-aug-robot-manipulation

首次在该仓库的 Git 工作树中执行：

    bash coordination/github_sync/install_hooks.sh

每次完成一项可发布代码、配置、文档或清单修改后执行：

    bash coordination/github_sync/sync_after_change.sh "说明这次修改"

脚本会核对 origin 与当前分支、先 fetch 检查远端没有并发前进、暂存工作树修改、扫描私钥/凭据/原始镜像路径及大文件、执行 staged diff 检查、提交、推送并对比远端 HEAD。安装后的 post-commit hook 还会在普通 git commit 后自动推送。任何命令失败都不能声称“已同步”；保留本地提交和错误回执，先解决权限、网络或冲突。禁止 force push 和静默覆盖他人提交。

公开同步范围是经审查可发布的代码、配置、文档和轻量来源清单。原始 trial、企业未许可资料、凭据、私钥、个人隐私和大体积镜像留在受控存储，用 SHA/manifest 指向。此限制优先于笼统的“git add all”。本目录脚本拒绝部分显而易见的危险路径和内容，但不能替代发布前人工审查。

常见图片、视频、NumPy 数组、TFRecord、压缩包和办公文档默认拒收，即使文件很小；要公开这类素材，先核分发权并另走单独审查流程。文本格式的 `.usda`、`.json` 等也可能包含未授权资料，提交前仍须人工核对来源。

当前 Mac 本地归档不是 Git 工作树，因此这些脚本在此处只完成语法和隔离仓库的正反例验证；它们不会自动监控本机文件变化。Grok Build 在 clone 后必须安装 hooks 并把 sync_after_change.sh 作为每次逻辑修改的收尾步骤。若 Grok Build 没有 shell/git，则以其 GitHub API 的 commit/tree/ref 更新和远端 SHA 读回实现同等检查，明确记录未能启用的 hook。
