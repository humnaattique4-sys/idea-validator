# Phase 6 platform

## Ingress reachability (fixed)

The UI was unreachable from the host for two reasons:

1. The kind host port mappings (`8080 -> 80`, `8443 -> 443`) are attached to the
   control-plane node, but the ingress-nginx controller pod was scheduled on the
   worker. The control-plane node now carries `ingress-ready=true` and the
   controller has a matching nodeSelector (`k8s/kind.yaml`, `scripts/kind-up.sh`).
2. A single Ingress applied `rewrite-target: /$2` to both paths. The UI path
   `/(.*)` has only one capture group, so every UI request was rewritten to `/`
   and nginx returned `index.html` for `/config.js` and `/assets/*`. The UI and
   API are now separate Ingress objects (`k8s/ingress.yaml`): `/` goes to the UI
   without rewriting, `/api(/|$)(.*)` goes to the gateway with the `/api` prefix
   stripped.

Verified from the host: `GET http://localhost:8080/` returns the SPA,
`/config.js` returns the runtime config, `/assets/index-*.js` returns
`application/javascript`, and `/api/health` returns 200.

## Build and cluster state

- Built all 16 service and job images from the repository root and tagged them `idea-validator/<name>:91864aa`.
- Created kind `idea-validator` on Kubernetes 1.32 with `disableDefaultCNI: true`; Calico v3.33.1, ingress-nginx v1.15.1, and metrics-server v0.9.1 reached Ready. Both kind nodes were Ready before application deployment.
- Kubeconform validated the rendered Kustomize resources (50 resources, 0 invalid).
- The application manifests were not applied. Importing the pinned Postgres image to the kind worker failed with a containerd disk I/O error. The Kubernetes API then timed out. At the time, Windows reported 12,828,672 bytes free on C: and 274,690,527,232 bytes free on D:. Moving the temporary image archive to D: avoided the host-temp write error, but did not resolve kind worker storage. No Docker data or files outside this repo were removed.
- Consequently, application pod readiness, NetworkPolicy probes, rollback, load, and `kubectl top pods` could not be measured in this run. The values below are the starting resource requests/limits in `k8s/workloads.yaml`, not measurements.

## Starting requests and limits

| Workload | CPU request | Memory request | CPU limit | Memory limit |
| --- | ---: | ---: | ---: | ---: |
| Gateway | 100m | 192Mi | 500m | 512Mi |
| UI | 25m | 64Mi | 200m | 128Mi |
| Profile | 100m | 128Mi | 500m | 512Mi |
| Orchestrator | 150m | 192Mi | 1 | 768Mi |
| Tools (M5) | 100m | 128Mi | 500m | 384Mi |
| KB | 250m | 512Mi | 1 | 1536Mi |
| Analyst | 100m | 128Mi | 500m | 384Mi |
| Ideation | 100m | 192Mi | 750m | 512Mi |
| Validators | 150m | 192Mi | 750m | 768Mi |
| Model server (M10) | 250m | 256Mi | 1 | 1024Mi |
| Verdict | 100m | 128Mi | 500m | 384Mi |
| Critic | 100m | 128Mi | 500m | 384Mi |
| AgentOps | 100m | 192Mi | 500m | 512Mi |
| Postgres | 250m | 384Mi | 1 | 1Gi |
| Redis | 50m | 64Mi | 250m | 256Mi |

The Jobs and CronJobs also have per-container requests and limits in their manifests. The gateway HPA targets 70% of its CPU request, with one to three replicas.

The deployed `finetune-jobs` image is a minimal model-import utility and now contains only `jobs/model_import.py`; it does not bundle the training stack. The only `torch` import is lazy in `jobs/finetune/train_lora.py`, which is not run by the model-import Job. No deployed image installs CUDA or Torch wheels. If a training container is introduced, install Torch from `https://download.pytorch.org/whl/cpu` with `--index-url` and keep that image out of the serving runtime.

## Repeatable measurement method

After resolving the kind storage issue, from Git Bash at the repo root:

```bash
IMAGE_SHA=91864aa scripts/deploy.sh
scripts/smoke_test.sh
python scripts/load_test.py --url http://localhost:8080/ --requests 120 --concurrency 12
kubectl top pods -n idea-validator
```

`load_test.py` reports elapsed time, requests per second, median/p95 latency, and HTTP status counts. Capture `kubectl top pods` immediately after the load. Update the table and the corresponding entries in `scripts/render_k8s_workloads.py` from those observed CPU/memory values, then regenerate `k8s/workloads.yaml`.

## Operational checks

```bash
scripts/netpol_test.sh
scripts/rollout_demo.sh
```

The first check must print a blocked external request from analyst and a successful request from M5 tools. The rollout demo sets a bad gateway image, observes the timeout, undoes the rollout, and checks recovery.

The current drift report target is `/app/eval/results/drift-YYYY-MM-DD.md` in the ingestion container, with its JSON sibling. The CronJob mounts the raw-data PVC; use `kubectl cp` to copy the report out after a successful ingestion run.
