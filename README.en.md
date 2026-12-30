# Hormel-gpu for Codex

[简体中文](README.md) · **English** · [MIT license](LICENSE) · [Cross-platform checks](https://github.com/TingxuanGu/Hormel-gpu/actions/workflows/offline.yml)

Use `$hormel-gpu` in Codex to run a local Python job on your lab's AutoDL private cloud. Review the file list and cost estimate before requesting one shared GPU. The job saves results on your personal volume, downloads and verifies them on your computer, then checks that the temporary container has stopped.

> **Start with step 1.** The local preview needs no Token, uploads no files and uses no AutoDL credit. A live run requires a lab account, sufficient credit and a separate `lab.json` from your administrator. This public repository provides no compute access, accounts, model weights or private connection settings.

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

## 2. Bind your personal volume in your regular AutoDL instance

Do this once. Sign in to [AutoDL private cloud](https://private.autodl.com/) with your own account, select your lab and start your own regular instance. CPU-only mode is sufficient. Normal instance charges apply while it is running.

1. Open **JupyterLab**, choose a folder in the file browser and click **Upload**. Select only [bind_volume.py](skills/hormel-gpu/scripts/bind_volume.py) from the repository you downloaded.
2. Open a **Terminal** in that folder and run the command below. If the file is missing, check your location with `pwd` and `ls`.
3. Copy the **64 hexadecimal characters** after `Personal volume ID:` for step 3. You can now stop your regular instance. It can stay off during normal elastic jobs.

```sh
python3 bind_volume.py
```

The script creates a random marker on the mounted `/root/autodl-fs` volume. Subsequent runs read the existing marker. Before uploading, the skill compares the volume ID with the one you saved. Stop and contact your administrator if the mount is missing, the ID differs or two accounts report the same ID.

## 3. Save your own Token on your computer

Get `lab.json` from your administrator and verify its source and SSH fingerprint. The examples assume the file is in your Downloads folder. Adjust the path if necessary. **Keep your Token out of this file, chat, command arguments and messages to other people.**

1. Sign in to your AutoDL private cloud account. Go to **Settings → Developer Token → Add Token** (设置 → 开发者 Token → 新增 Token). Copy the new Token. If you cannot find the option, ask your administrator to check your membership permissions.
2. Run the appropriate command in **a terminal on your own computer**. Do not run login in JupyterLab or a chat window.
3. At `Your private AutoDL token:`, paste your Token and press Enter. At `Personal volume ID from bind_volume.py:`, paste the ID from step 2 and press Enter. Both inputs stay hidden.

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

`Saved in system vault` confirms that the credentials were saved and the deployment list was accessible. No GPU has been requested. The Token and volume ID are stored in Windows Credential Manager, macOS Keychain or Linux Secret Service. Linux requires an active D-Bus session and an unlocked keyring. Connection settings are stored separately in `~/.hormel-gpu/lab.json`.

## 4. Run your first job in Codex

Open your project folder in Codex. Choose the route explicitly. The skill does not switch routes automatically.

| Location | Prerequisite | Option |
| --- | --- | --- |
| On campus | Connect to a campus network authorized by your lab | `--route campus` |
| Off campus | Sign in to the lab's LazyCat gateway client first | `--route gateway` (default) |

**Preview first.** Paste this into Codex. Off campus, replace “campus route” with “gateway route”.

> Use $hormel-gpu to preview the built-in demo over the campus route. Put results in this project's runs folder. Show the upload list, time limits and estimated credit use. Do not submit yet.

**Submit once after review.** This uses your account's virtual credit. Keep your computer awake and online until the download finishes.

> Submit the job once using the settings I just reviewed. Check the CUDA output, file checksums and container shutdown. Tell me where to find the local results.

The demo uses synthetic data and relies on Geneformer, scGPT and R in the lab's v2 image. A successful `summary.json` reports `458` for `squares` and results for both models. Labs using another image should adapt the interpreter path and demo dependencies first.

**For your own project**, try this prompt:

> Use $hormel-gpu to review scripts/run.py with raw_data/sample.h5ad as input. Limit computation to 600 seconds, use the gateway route and save results to runs. Preview first and wait for my confirmation.

Your Python script reads files by their original names from `HORMEL_INPUT` and writes at least one regular file to `HORMEL_OUTPUT`. The current run ID is in `HORMEL_RUN_ID`. Supporting scripts are placed beside the entry script. The container can read your entire personal volume. Run only trusted code and upload only data you are authorized to process.

## 5. Check results, charges and shutdown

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
- **Administrator configuration**. Provide `lab.json` separately with `machine`, `image`, `gateway`, `campus`, `port_min`, `port_max` and `fingerprint`. Recheck the Ed25519 host key's SHA-256 fingerprint after host or image changes. Keep connection settings, credentials and job outputs out of version control.
- **Verification scope**. GitHub Actions runs offline checks on all three platforms. Verify actual member billing, cross-account volume isolation and GPU release in your tenant using the [acceptance checklist in Chinese](ACCEPTANCE.md). Start with synthetic data.

</details>

[Skill and command options in Chinese](skills/hormel-gpu/SKILL.md) · [AutoDL elastic deployment API](https://private.autodl.com/docs/esd_api_doc/) · [MIT license](LICENSE)
