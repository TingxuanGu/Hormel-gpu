---
name: hormel-gpu
description: 在 Windows、macOS 或 Linux 上用本人 AutoDL 私有云账号完成 Hormel 实验室单卡计算，上传选定的 Python 脚本和数据，验证个人盘、回传结果、确认 GPU 已释放。用于明确要求弹性 GPU 运行、估算费用或恢复结果，不接管个人常驻实例。
---

# Hormel-gpu 弹性计算

先确定本次允许上传的文件、计算目的、最长时间、费用范围和本地保存位置。只问方案时不申请资源。仅运行本人授权且可信的代码，检查输入、外联、读写和依赖。镜像能读取本人整个个人盘，上传清单并不能隔离恶意代码。不要接收、显示、转存密码或 Token，不使用管理员账号。

## 首次登录

使用随技能安装的 [lab.json](lab.json)。如果未配置凭证，请用户在本机私密终端执行下方命令并仅在隐藏提示中输入自己的 AutoDL 开发者 Token。将命令中的 python 和脚本路径替换为本机技能虚拟环境和入口的绝对路径。不要向用户索取个人盘 ID、额外配置文件或 Token。

```text
python -I -B scripts/hormel.py --login
```

登录会核验部署列表读取权限，不申请 GPU。首次获准提交时在同一弹性容器内核对账号、个人挂载与绑定标记，自动保存个人盘摘要后才上传。无需启动普通实例。校验失败时不要删除标记或自动重新绑定。

## 执行

用本技能目录下的 .venv Python 或已安装 requirements.txt 的 Python 3.12，入口为 scripts/hormel.py。Windows 用 .venv/Scripts/python.exe，macOS 和 Linux 用 .venv/bin/python。以下命令中的 python 与路径都替换为实际绝对路径。默认 gateway 路径需登录课题组的网关客户端，校内可用 --route campus。

1. 先预览，不联网。--input、--support 和 --arg 可重复。只收普通文件，同类名称不能重复，避免文件名冲突。不要打包整个目录。单次运行仅一张共享 4090，显存与空闲算力以实测为准。
2. 检查预览中的本地文件、单价上限和预估命令耗时。默认等待上传 90 秒、计算 165 秒、回传 70 秒，最大回传 10 GiB。限制可用 --upload、--compute、--download、--max-gib 调整。估算不含平台启动、销毁延迟和最小计费，按实际账单结算。只有明确授权后才追加 --submit。保持客户端联网、唤醒并等到结束，不重复提交。
3. 脚本运行在个人盘 /root/autodl-fs/Hormel-GPU/<run_id>/。用环境变量 HORMEL_INPUT 读取输入，HORMEL_OUTPUT 存放结果，HORMEL_RUN_ID 记录编号。辅助脚本和入口同目录。输出至少一个普通文件，不能包含链接。记录参数、版本、设备、随机种子和验证指标，失败时返回非零。允许复用本人已授权的个人盘数据。
4. 核对本机输出目录下的 <run_id>/verified.json、results/<run_id>/、logs/<run_id>.md 和 logs/transfer.md。核实返回码、哈希、业务结果、CUDA 实际利用，以及停止状态和运行中与启动中均为零。扣费只认账单，个人盘标记匹配不能证明后台已正确隔离其他用户。

```text
python -I -B scripts/hormel.py --entry run.py --input sample.h5ad --support helper.py --arg=--batch --arg=4 --compute 600 --out my-results --reason "单卡推理" --route campus
python -I -B scripts/hormel.py --demo --out check
```

--demo 用合成数字和镜像内置合成细胞验证 CUDA、Geneformer、scGPT 与 RDS，不能替代用户数据分析。

## 异常

- 账号、个人盘、指纹、机器、单价或 SSH 入口校验失败时，停止核对，不绕过检查。不要读取别人的数据。每个账号只操作自己本次的弹性部署。
- 如果创建响应丢失，先按 submission.json 的唯一名称查平台。已有编号可用 --status 部署编号 查询。若自动释放未确认，在个人控制台查同一编号并停止，不能盲目重投。脚本不会删除部署记录。
- 下载中断时，先确认个人盘中任务已经完成。可从自己的已开机实例取文件，或者用 --fetch 运行编号 --out 新目录 预览补取。补取加 --submit 会申请新的计费单卡，只取文件，不重算，须单独确认。未校验文件不得标记成功。
