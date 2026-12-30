# Hormel-gpu 弹性计算

**内部验收版，暂不分发。** 在 Codex 里用 `$hormel-gpu` 预览一次单卡任务。经本人确认后，通过个人 AutoDL 开发者 Token 申请弹性容器，传入已选文件并运行脚本。计算结果留在个人盘，校验后下载到本机。程序最后核对容器是否已停止。

[三平台离线检查](../../actions/workflows/offline.yml) 覆盖 Windows、macOS 和 Linux。普通账号的实际扣费、跨账号存储隔离、并发限制和 GPU 释放尚待 [现场验收](ACCEPTANCE.md)。在验收之前只用合成数据，不上传研究数据。

## 1. 安装到本机 Codex

准备 Python 3.12、Git、可用的系统凭证库以及仓库读取权限。Linux 桌面需要解锁 Secret Service 和 D-Bus 会话。无凭证库时登录会失败，不会降级成明文文件。以下命令在克隆后的仓库根目录执行，复制前确认目标目录不存在。自定义 CODEX_HOME 的用户请改用相应根目录。

**Windows PowerShell**

```powershell
$dst = Join-Path $HOME '.codex/skills/hormel-gpu'
if (Test-Path $dst) { throw '目标已存在，请先核对版本' }
New-Item -ItemType Directory -Force (Split-Path $dst) | Out-Null
Copy-Item -Recurse ./skills/hormel-gpu $dst
Set-Location $dst
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -I -B scripts/hormel.py --demo
```

**macOS 或 Linux**

```sh
(
  set -e
  dst="$HOME/.codex/skills/hormel-gpu"
  mkdir -p "$HOME/.codex/skills"
  mkdir "$dst"
  cp -R skills/hormel-gpu/. "$dst/"
  cd "$dst"
  python3.12 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
  .venv/bin/python -I -B scripts/hormel.py --demo
)
```

看到 Dry run 表示预览成功。重新打开 Codex 会话即可查找技能。安装与预览不需要 AutoDL Token。计算前先核对脚本来源和依赖。

## 2. 在自己的普通实例中绑定个人盘

首次使用需进入自己的普通实例一次，可以无卡。将仓库里的 `skills/hormel-gpu/scripts/bind_volume.py` 通过 JupyterLab 上传到该实例，在该目录的终端运行：

```sh
python3 bind_volume.py
```

它只在已挂载的个人盘创建一次随机标记，重复运行返回相同的 64 位标记摘要。不要复制别人的标记。把本人的摘要留给下一步。完成后可以关闭普通实例。若盘未挂载或两个不同账号的标记相同，停止并联系管理员。

## 3. 在本机绑定自己的 Token

从管理员单独取得本机用的 lab.json，核对来源与 SSH 指纹。到 AutoDL 私有云的「设置 → 开发者 Token」创建本人 Token。在本机真实终端进入已安装的技能目录后执行相应命令，按提示输入 Token 和个人盘标记摘要。不要把凭证发给 Codex、同学、管理员或粘贴到命令参数里。

```powershell
Set-Location "$HOME/.codex/skills/hormel-gpu"
.\.venv\Scripts\python.exe -I -B scripts/hormel.py --login --lab "$HOME/Downloads/lab.json"
```

```sh
cd "$HOME/.codex/skills/hormel-gpu"
.venv/bin/python -I -B scripts/hormel.py --login --lab "$HOME/Downloads/lab.json"
```

登录仅验证读取部署列表的权限。Token 和标记摘要保存在操作系统的个人凭证库，服务名为 Hormel-gpu/AutoDL-private/v1，默认配置名 student。非敏感连接配置保存在用户主目录的 .hormel-gpu/lab.json。每位学生单独使用自己的操作系统账号。更换 Token 时先在平台撤销旧 Token，再从系统凭证管理器移除对应项并重新登录。需切换配置时显式使用 --profile 名称。

## 4. 给 Codex 下达任务

> 用 $hormel-gpu 预览 scripts/run.py 和 raw_data/example.h5ad，计算最多 10 分钟，走校内网络，结果放在本项目的 runs 目录。先告诉我文件清单和费用估计。

确认后再要求提交一次。校内指定 `--route campus`。校外先登录课题组网关客户端，使用默认的 `--route gateway`。两条路径由使用者明确选择。保持电脑唤醒并联网。演示用 `--demo`，提交才加 `--submit`。

每个任务对应唯一运行编号。脚本读取 HORMEL_INPUT，写到 HORMEL_OUTPUT，记录 HORMEL_RUN_ID。远程目录为个人盘下的 Hormel-GPU/运行编号。本机检查 verified.json 中的返回码和文件摘要，以及 logs/transfer.md 中的停止状态。默认最大回传 10 GiB。上传、计算和回传都可能计费。容器启动和结算延迟会影响实扣，预估值不构成费用保证。

如果网络中断，先在控制台核实任务状态。可以从自己的普通实例取已完成的结果。如果选择技能的 --fetch 加 --submit，会重新申请一张计费单卡来取回文件，请另行确认。不能将 API 请求超时当作提交失败重复操作。

## 维护

只分发 skills/hormel-gpu 文件夹中的代码及说明，不附带本机虚拟环境、个人目录或运行产物。管理员连接配置另行提供，字段为 machine、image、gateway、campus、port_min、port_max、fingerprint。SSH 指纹须由可信管理员提供，使用 Ed25519 的 SHA256 指纹。不得通过跳过校验排错。每次变更机器或镜像后重新核实。

离线检查使用 Python 3.12，在仓库根目录独立虚拟环境安装 skills/hormel-gpu/requirements.txt 后运行 `python -B -m unittest discover -s tests -v`。测试用模拟平台和本机匿名套接字，不连接 AutoDL，不能证明真实 GPU 或账户权限。

[私有云弹性部署 API](https://private.autodl.com/docs/esd_api_doc/) · [用户隔离设置](https://private.autodl.com/docs/setting/)
