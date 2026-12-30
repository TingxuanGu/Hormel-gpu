# Hormel-gpu for Codex

[简体中文](README.md) · **English** · [MIT license](LICENSE) · [Cross-platform checks](https://github.com/TingxuanGu/Hormel-gpu/actions/workflows/offline.yml)

Use `$hormel-gpu` in Codex to run a local Python job on your lab's AutoDL private cloud. Review the file list and cost estimate before requesting one shared GPU. The job saves results on your personal volume, downloads and verifies them on your computer, then checks that the temporary container has stopped.

> **The only credential you enter is your own AutoDL developer Token.** The skill includes the lab's [lab.json](skills/hormel-gpu/lab.json). Installation and local previews require no Token, upload no job data and request no GPU. Live jobs require lab membership, available credit and network access.

## 1. Install on your computer

Install [Codex](https://developers.openai.com/codex/skills/), [Python 3.12](https://www.python.org/downloads/) and [Git](https://git-scm.com/downloads). Open a terminal in a directory that does not already contain a Hormel-gpu folder. If you downloaded and extracted the [repository ZIP](https://github.com/TingxuanGu/Hormel-gpu/archive/refs/heads/main.zip), open the extracted repository root and skip the first two lines of the relevant block.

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

### macOS / Linux · Terminal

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

Look for `Dry run. No network or credential access.` to confirm the local preview worked. Type `$hormel-gpu` in Codex. If the skill does not appear, restart Codex. If you already installed it in `~/.codex/skills/hormel-gpu`, keep that location and adjust the commands below instead of installing another copy.

## 2. Sign in once on your computer

1. Sign in to [AutoDL private cloud](https://private.autodl.com/) with your own account, select your lab and open **Settings → Developer Token → Add Token** (设置 → 开发者 Token → 新增 Token). Create and copy your Token. Ask your administrator about member permissions if the option is missing.
2. In **a terminal on your own computer**, run the command for your operating system. You do not need to start a regular instance, upload a setup script or enter a volume ID.
3. At `Your private AutoDL token:`, paste your Token and press Enter. Input stays hidden. **Keep the Token out of chat, command arguments, source code and the public lab.json. Never send it to another person.**

**Windows PowerShell**

```powershell
$dst = Join-Path $HOME '.agents/skills/hormel-gpu'
& "$dst/.venv/Scripts/python.exe" -I -B "$dst/scripts/hormel.py" --login
```

**macOS / Linux**

```sh
dst="$HOME/.agents/skills/hormel-gpu"
"$dst/.venv/bin/python" -I -B "$dst/scripts/hormel.py" --login
```

`Saved in system vault` confirms that the credentials were saved and the deployment list was accessible. No GPU has been requested and nothing has been written to the personal volume. The Token is stored in Windows Credential Manager, macOS Keychain or Linux Secret Service. Linux requires an active D-Bus session and an unlocked keyring.

## 3. Run your first job in Codex

Open your project folder in Codex. Choose the route explicitly. The skill does not switch routes automatically.

| Location | Prerequisite | Option |
| --- | --- | --- |
| On campus | Connect to a campus network authorized by your lab | `--route campus` |
| Off campus | Sign in to the lab's LazyCat gateway client first | `--route gateway` (default) |

**Preview first.** Paste this into Codex. Off campus, replace “campus route” with “gateway route”.

> Use $hormel-gpu to preview the built-in demo over the campus route. Put results in this project's runs folder. Show the upload list, time limits and estimated credit use. Do not submit yet.

**Submit once after review.** This uses your account's virtual credit. Keep your computer awake and online until the download finishes.

> Submit the job once using the settings I just reviewed. Check the CUDA output, file checksums and container shutdown. Tell me where to find the local results.

**The first submitted job binds your volume automatically.** The skill verifies the SSH host key, container ID and personal mount. It creates or checks a random volume marker and an account marker in the volume root, then saves the volume digest in your local credential store. Uploads start only after verification. No extra container is needed. Existing installations check the previous volume marker first. A conflicting account or a changed volume stops the transfer.

The demo uses synthetic data and relies on Geneformer, scGPT and R in the lab's v2 image. A successful `summary.json` reports `458` for `squares` and results for both models. Labs using another image should adapt the interpreter path and demo dependencies first.

**For your own project**, try this prompt:

> Use $hormel-gpu to review scripts/run.py with raw_data/sample.h5ad as input. Limit computation to 600 seconds, use the gateway route and save results to runs. Preview first and wait for my confirmation.

Your Python script reads files by their original names from `HORMEL_INPUT` and writes at least one regular file to `HORMEL_OUTPUT`. The current run ID is in `HORMEL_RUN_ID`. Supporting scripts are placed beside the entry script. The container can read your entire personal volume. Run only trusted code and upload only data you are authorized to process.

## 4. Check results, charges and shutdown

| Check | Where to look |
| --- | --- |
| Local results | `runs/<run_id>/results/<run_id>/`. For the demo, open `summary.json` first. |
| Remote copy | `/root/autodl-fs/Hormel-GPU/<run_id>/` on your personal volume |
| Integrity | `runs/<run_id>/verified.json` lists SHA-256 checksums and `status.returncode`. A successful exit code is 0. |
| Shutdown | Check `runs/<run_id>/logs/transfer.md` and the console. Look for a stopped deployment with both running and starting counts at 0. |
| Actual cost | Use the deployment ID to find the charge in your account. The run ID identifies files, the deployment ID identifies the platform job. |

Default limits are 90 seconds for upload, 165 seconds for computation, 70 seconds for download and 10 GiB of returned data. Each request targets one shared 4090 at a maximum listed rate of 1 virtual credit per hour. Transfers can incur charges. The estimate excludes startup and shutdown delays and minimum billing. Check the platform bill for the final amount.

<details>
<summary>Troubleshooting and administrator notes</summary>

- **Profile exists**. An existing profile can already be used. To rotate a Token, revoke the old one on AutoDL, remove the corresponding `student` entry for `Hormel-gpu/AutoDL-private/v1` from the OS vault and log in again. Use the same `--profile` on every command if you choose a custom profile.
- **SSH fingerprint or volume mismatch**. Ask your administrator to check the configuration and mount. Do not bypass the check.
- **Timeout or lost connection**. Find the deployment name in `submission.json` and check the console before retrying. Ask Codex to run `--status DEPLOYMENT_ID` if you have the ID. If the job has finished but the deployment is still running, verify its ID before stopping it.
- **Recover results**. Read completed results from the personal volume in your regular instance, or preview recovery with `--fetch RUN_ID --out NEW_DIRECTORY`. Adding `--submit` requests another billed GPU container to retrieve files without recomputing.
- **Upgrading**. Keep your existing credentials and virtual environment. Update `lab.json`, `scripts/`, `agents/` and `SKILL.md` together in the original skill directory. No new login is required. The old `--lab` argument has been removed.
- **Shared settings**. The bundled [lab.json](skills/hormel-gpu/lab.json) contains machine and image IDs, both network routes, the port range and the SSH public key fingerprint. Install from a trusted source. Administrators should recheck the fingerprint after host or image changes. Keep personal credentials, job data and logs out of version control.
- **Verification scope**. First use depends on AutoDL mounting an isolated directory for the correct account. Markers detect changes but cannot enforce server-side isolation. GitHub Actions runs offline checks on three platforms. A synthetic run with the creator account verified first binding, computation, download and release. Member billing and isolation between accounts still need [tenant checks](ACCEPTANCE.md).

</details>

[Skill and command options in Chinese](skills/hormel-gpu/SKILL.md) · [AutoDL elastic deployment API](https://private.autodl.com/docs/esd_api_doc/) · [MIT license](LICENSE)
