# Use OpenCode for development workers

OpenCode is the tool-using worker, not the model provider. This adapter supports the OpenAI Responses lane (`openai-codex` in Proctor); it does not require an OpenCode account or `opencode auth login`. The existing broker remains responsible for credential sourcing and quota policy. Do not copy credentials or an OpenCode home into a worker.

## Enable for one project

1. Stage an operator-reviewed **standalone Linux OpenCode executable** for the runner architecture at `/opt/proctor/harness/opencode`, owned by root and executable, with every parent directory root-owned and not writable by untrusted users. The executable and runner image are privileged trusted control-plane inputs; review and pin their exact bytes. Use a pinned official distribution; do not point at the npm launcher or a host symlink to that launcher. The fixture targets version **1.19.6**; verify it for the exact binary and runner image before deployment. The binary is copied into the next base image; changing its contents changes the image tag.
2. In a `[harness]` section of `/etc/proctor/settings.toml`, set `opencode_binary = "/opt/proctor/harness/opencode"`. Keep your existing budget, quota, provider and price configuration. Reload the supervisor configuration according to your deployment before submitting a job.
3. In an existing project's `project.toml`, add `"opencode"` to `[harness].allowed` and set `[harness].default = "opencode"`. Keep the current approved GPT worker model, or set `[harness.default_models].opencode` to that model if the project uses per-harness defaults. Do not overwrite the registry with `project add --force`. For a new project, configure the project registry deliberately before submitting.
4. Verify the staged path and permissions before use. Run `proctor submit PROJECT 'Implement the scoped change' -a 'Describe the observable result'`. An explicit `--harness opencode` also works without making it the default. `proctor status JOB_ID` shows the selected harness/model and gateway-metered usage. To roll back new submissions, restore the prior project default; this does not convert jobs already in the queue.

The worker runs `opencode run` with the `build` agent and JSON output in `/work`. Its session ID is retained per job for repair rounds. Project config loading, external plugins, sharing and model catalog fetches are disabled. The worker gets the attempt token, not the upstream credential. Time limits, gateway enforcement, role scope, isolated candidate checks and the separate reviewer still belong to Proctor. OpenCode's permissions and configuration are not a security sandbox; container and host isolation remain separate deployment requirements. OpenCode's own event cost is not a billing source.

## Test without using model quota

From the repository root, set `OPENCODE_BIN` to the absolute path of the standalone binary and `IMAGE` to an existing Linux runner image with Bash, Python 3.11+, and the runtime libraries for the binary. No model or Docker network is required at runtime:

```bash
docker run --rm --pull never --network none --cap-drop ALL --security-opt no-new-privileges \
  --user 10001:10001 --read-only --tmpfs /tmp:mode=1777 \
  --tmpfs /work:uid=10001,gid=10001 --tmpfs /job/out:uid=10001,gid=10001 \
  --tmpfs /home/proctor:uid=10001,gid=10001 -w /work \
  -e PYTHONPATH=/src -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$PWD/proctor:/src/proctor:ro" -v "$PWD/tests/opencode_wire_smoke.py:/src/smoke.py:ro" \
  -v "$PWD/runner:/opt/proctor:ro" -v "$PWD/tests/opencode_prompt.txt:/job/in/prompt.md:ro" \
  -v "$OPENCODE_BIN:/opt/harness/opencode:ro" "$IMAGE" python3 /src/smoke.py
```

This runs the real binary and runner. A loopback fixture checks the model, credential and Responses request, supplies a shell-tool request, verifies the resulting file, then exercises a second worker invocation with the same session. It is not a production credential or upstream compatibility test.
