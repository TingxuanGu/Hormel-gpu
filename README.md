# Hormel-gpu 弹性计算

**简体中文** · [English](README.en.md) · [MIT 许可证](LICENSE) · [三平台测试](https://github.com/TingxuanGu/Hormel-gpu/actions/workflows/offline.yml)

用 `$hormel-gpu` 在 Codex 里把本地 Python 任务交给课题组的 AutoDL 私有云。你先看文件清单和费用估计，确认后再申请一张共享 GPU。任务把结果保存在个人盘，校验后下载到电脑，最后检查弹性容器是否已停止。

> **第一次用，先试第 1 步。** 安装后的本地预览不需要 Token，不上传文件，也不扣 AutoDL 额度。真正计算需要课题组账号、可用额度和管理员单独提供的 `lab.json`。公开仓库不提供算力、账号、模型权重或实验室连接配置。

## 1. 在自己的电脑上安装

准备好 [Codex](https://developers.openai.com/codex/skills/)、[Python 3.12](https://www.python.org/downloads/) 和 [Git](https://git-scm.com/downloads)。选择一个没有同名文件夹的位置打开终端。如果已下载并解压 [仓库 ZIP](https://github.com/TingxuanGu/Hormel-gpu/archive/refs/heads/main.zip)，先进入解压后的仓库根目录，跳过下面的克隆和进入目录两行。

### Windows · PowerShell

```powershell
git clone https://github.com/TingxuanGu/Hormel-gpu.git
Set-Location Hormel-gpu
$dst = Join-Path $HOME '.agents/skills/hormel-gpu'
if (Test-Path $dst) { throw 'Skill already exists. Check the installed version first.' }
New-Item -ItemType Directory -Force (Split-Path $dst) | Out-Null
Copy-Item -Recurse ./skills/hormel-gpu $dst
py -3.12 -m venv "$dst/.venv"
& "$dst/.venv/Scripts/python.exe" -m pip install -r "$dst/requirements.txt"
& "$dst/.venv/Scripts/python.exe" -I -B "$dst/scripts/hormel.py" --demo
```

### macOS / Linux · 终端

```sh
git clone https://github.com/TingxuanGu/Hormel-gpu.git
cd Hormel-gpu
(
  set -e
  dst="$HOME/.agents/skills/hormel-gpu"
  mkdir -p "$HOME/.agents/skills"
  mkdir "$dst"
  cp -R skills/hormel-gpu/. "$dst/"
  python3.12 -m venv "$dst/.venv"
  "$dst/.venv/bin/python" -m pip install -r "$dst/requirements.txt"
  "$dst/.venv/bin/python" -I -B "$dst/scripts/hormel.py" --demo
)
```

最后出现 `Dry run. No network or credential access.` 表示本地预览成功。打开 Codex 输入 `$hormel-gpu`，如果找不到，重启 Codex。若已装在旧目录 `~/.codex/skills/hormel-gpu`，请沿用原路径并相应修改后续命令，避免重复安装。

## 2. 在自己的 AutoDL 普通实例里绑定个人盘

只需做一次。先用自己的账号登录 [AutoDL 私有云](https://private.autodl.com/)，进入课题组，启动本人的普通实例。可以选无卡模式，普通实例开机按平台规则计费。

1. 打开实例的 **JupyterLab**，在左侧文件区选一个目录，点击上传，选择刚下载的 [bind_volume.py](skills/hormel-gpu/scripts/bind_volume.py)。只需要上传这个文件。
2. 在该目录打开 **Terminal**，执行下方命令。若提示找不到文件，先用 `pwd` 和 `ls` 确认当前目录。
3. 复制 `Personal volume ID:` 后的 **64 个十六进制字符**，下一步要用。完成后可以关停普通实例，日常弹性计算无需将它开着。

```sh
python3 bind_volume.py
```

这个脚本在挂载的 `/root/autodl-fs` 创建随机标记，再次运行会读取同一标记。后续上传前会比对个人盘 ID。若未挂载、标记不匹配，或不同账号得到相同 ID，请停止并联系管理员。

## 3. 在自己的电脑上配置个人 Token

先向管理员领取 `lab.json`，确认文件来源和 SSH 指纹。以下命令假设它在本机的下载目录，若位置不同请改路径。**不要把 Token 写入这个文件，也不要发给 Codex、管理员或同学。**

1. 登录自己的 AutoDL 私有云账号，打开 **设置 → 开发者 Token → 新增 Token**，复制刚创建的 Token。找不到入口时请管理员检查成员权限。
2. 回到**自己电脑的终端**运行对应命令。不要在 JupyterLab 或聊天窗口执行登录。
3. 看到 `Your private AutoDL token:` 时粘贴 Token 并回车。看到 `Personal volume ID from bind_volume.py:` 时粘贴第 2 步的 ID 并回车。两次输入都不会回显。

**Windows PowerShell**

```powershell
$dst = Join-Path $HOME '.agents/skills/hormel-gpu'
& "$dst/.venv/Scripts/python.exe" -I -B "$dst/scripts/hormel.py" --login --lab "$HOME/Downloads/lab.json"
```

**macOS / Linux**

```sh
dst="$HOME/.agents/skills/hormel-gpu"
"$dst/.venv/bin/python" -I -B "$dst/scripts/hormel.py" --login --lab "$HOME/Downloads/lab.json"
```

出现 `Saved in system vault` 表示凭证已保存，部署列表查询通过。此时尚未申请 GPU。Token 和个人盘 ID 存放在 Windows 凭据管理器、macOS 钥匙串或 Linux Secret Service 中。Linux 需要可用的 D-Bus 会话和已解锁的密钥环。实验室配置另存于 `~/.hormel-gpu/lab.json`。

## 4. 在 Codex 里运行第一个任务

在 Codex 中打开自己的项目目录。选择一条网络路径，程序不会自动切换。

| 你在哪里 | 需要准备 | 选项 |
| --- | --- | --- |
| 校内可直连的网络 | 确认已接入课题组允许的校内网段 | `--route campus` |
| 校外 | 先登录课题组指定的懒猫微服客户端 | `--route gateway`，默认 |

**先预览。** 下面这句可直接发给 Codex。校外用户把“校内直连”换成“校外网关”。

> 用 $hormel-gpu 预览内置演示，走校内直连，结果放到当前项目的 runs 目录。告诉我会上传哪些文件、预计用时和额度，先不要提交。

**确认后再提交一次。** 这一步会消耗本人账号的虚拟额度。保持电脑联网、唤醒，等待回传结束。

> 按刚才预览的参数提交一次。完成后核对 CUDA 结果、文件校验值和容器停止状态，告诉我本地结果目录。

内置演示使用合成数据，依赖课题组 v2 镜像中的 Geneformer、scGPT 和 R 环境。成功时 `summary.json` 中的 `squares` 应为 `458`，并列出两种模型的结果。若其他实验室采用不同镜像，需先适配解释器路径与演示依赖。

**换成自己的任务时**，可以这样说：

> 用 $hormel-gpu 检查 scripts/run.py，输入是 raw_data/sample.h5ad，计算限时 600 秒，走校外网关。把结果写到 runs，先预览，等我确认后再提交。

脚本通过 `HORMEL_INPUT` 读取按原文件名上传的输入，通过 `HORMEL_OUTPUT` 写出至少一个普通文件，`HORMEL_RUN_ID` 是本次编号。辅助脚本与入口放在同一目录。容器可以访问本人整个个人盘，只运行可信脚本，不上传未经授权的数据。

## 5. 查结果、费用与释放状态

| 要核对什么 | 在哪里看 |
| --- | --- |
| 计算结果 | 本机 `runs/<run_id>/results/<run_id>/`，演示先看 `summary.json` |
| 远程副本 | 个人盘 `/root/autodl-fs/Hormel-GPU/<run_id>/` |
| 文件是否完整 | 本机 `runs/<run_id>/verified.json` 内的 SHA-256 清单及 `status.returncode`，成功返回码为 0 |
| 容器是否停止 | `runs/<run_id>/logs/transfer.md` 和个人控制台，确认已停止、运行中和启动中均为 0 |
| 实际扣费 | 用部署编号查个人账单。运行编号用于找文件，部署编号用于查平台 |

默认等待上传 90 秒、计算 165 秒、回传 70 秒，默认最多回传 10 GiB。单次申请一张共享 4090，单价筛选上限为每小时 1 虚拟元。传输也占用资源，预估未计入启动、停止延迟和最低计费。最终金额以平台账单为准。

<details>
<summary>常见问题和管理员说明</summary>

- **登录提示 Profile exists**。已绑定的账号可直接预览和使用。要更换 Token，先在平台撤销旧 Token，再移除系统凭证库中服务 `Hormel-gpu/AutoDL-private/v1` 对应的 `student` 项并重新登录。若使用 `--profile`，后续操作都指定同一个名称。
- **SSH 指纹或个人盘不匹配**。请管理员核对配置和挂载，不要跳过检查。
- **创建超时或网络中断**。先按 `submission.json` 的部署名称在平台查看，避免重复提交。也可让 Codex 用 `--status 部署编号` 查询。若资源仍在运行且任务已结束，核对编号后停止该部署。
- **补取结果**。已完成的结果可在本人的普通实例里从个人盘读取。也能用 `--fetch 运行编号 --out 新目录` 预览。再加 `--submit` 会申请新的计费单卡，仅取文件，不重算。
- **管理员配置**。单独提供 `lab.json`，包括 `machine`、`image`、`gateway`、`campus`、`port_min`、`port_max`、`fingerprint`。更换机器或镜像后重新核对 Ed25519 主机密钥的 SHA-256 指纹。不要将连接配置、凭证或任务产物提交到仓库。
- **验证范围**。GitHub Actions 检查三个系统的离线行为。普通成员实际扣费、跨账号隔离和 GPU 释放仍需在目标租户按[验收清单](ACCEPTANCE.md)核实。请先用合成数据确认这些行为。

</details>

[技能与命令参数](skills/hormel-gpu/SKILL.md) · [AutoDL 弹性部署 API](https://private.autodl.com/docs/esd_api_doc/) · [MIT 许可证](LICENSE)
