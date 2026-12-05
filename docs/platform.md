# Phase 6 platform

## Build and cluster state

- Built 16 service/job images from the repository root, tagged once per image as `idea-validator/<name>:5820af3`. Sizes ranged from UI 74.2 MB to KB 1.16 GB; ingestion was 803 MB, finetune-jobs 177 MB, and the remaining services were 207?275 MB. These are Docker-reported logical image sizes.
- Ran kind `idea-validator` with Kubernetes 1.32, `disableDefaultCNI: true`, Calico v3.33.1, ingress-nginx v1.15.1, and metrics-server v0.9.1. The full application services and StatefulSets reached Ready.
- Kubeconform: 50 valid resources, 0 invalid; 2 unsupported resource kinds were skipped.
- The seeded database contained 1,804 cards: GitHub 615, Hacker News 594, Product Hunt 595. Initial ingestion and model import completed.
- Retrieval evaluation: vector recall@5 0.86, recall@10 0.88, MRR 0.8233; keyword 0.3533, 0.5533, 0.3879; hybrid 0.94, 0.96, 0.94.

## Load and measured resource use

Method: 120 concurrent-capable HTTP GET requests (12 workers) to the live gateway `/ready` endpoint via `kubectl port-forward service/gateway 8080:8000`; all 120 returned HTTP 200. Elapsed 5.522 seconds, throughput 21.73 requests/sec, median latency 529.4 ms, p95 697.1 ms. Immediately after load, `kubectl top pods -n idea-validator` reported the readings below. Metrics-server readings are a short-window sample, so requests include headroom and limits remain the configured safety ceilings.

| Workload | Measured CPU | Measured memory | CPU request / limit | Memory request / limit |
| --- | ---: | ---: | ---: | ---: |
| Gateway | 7m | 49Mi | 25m / 500m | 96Mi / 512Mi |
| UI | 1m | 11Mi | 10m / 200m | 32Mi / 128Mi |
| Profile | 5m | 78Mi | 25m / 500m | 96Mi / 512Mi |
| Orchestrator | 6m | 44Mi | 25m / 1 | 96Mi / 768Mi |
| Tools | 5m | 46Mi | 25m / 500m | 64Mi / 384Mi |
| KB | 4m | 73Mi | 25m / 1 | 128Mi / 1536Mi |
| Analyst | 4m | 45Mi | 25m / 500m | 96Mi / 384Mi |
| Ideation | 6m | 42Mi | 25m / 750m | 64Mi / 512Mi |
| Validators | 7m | 43Mi | 25m / 750m | 64Mi / 768Mi |
| Model server | 5m | 43Mi | 25m / 1 | 64Mi / 1024Mi |
| Verdict | 4m | 39Mi | 25m / 500m | 64Mi / 384Mi |
| Critic | 5m | 42Mi | 25m / 500m | 64Mi / 384Mi |
| AgentOps | 4m | 71Mi | 25m / 500m | 96Mi / 512Mi |
| Postgres | 18m | 80Mi | 50m / 1 | 128Mi / 1Gi |
| Redis | 21m | 11Mi | 50m / 250m | 32Mi / 256Mi |

Ingestion and retrieval evaluation needed substantially more resources than idle services during their one-time bootstrap; those Jobs retain their measured high requests: ingestion 1 CPU/1536Mi request, 2 CPU/2Gi limit; retrieval evaluation 500m/1Gi request and 2 CPU/3Gi limit.

The deployed `finetune-jobs` image is a minimal model-import utility and does not bundle Torch. Training code imports Torch lazily and is not run in the serving or model-import workloads. If a training image is added, use CPU-only wheels from `https://download.pytorch.org/whl/cpu`.

## Operational checks

- `scripts/netpol_test.sh`: analyst egress blocked; M5 tools external request succeeded with HTTP 200.
- `scripts/rollout_demo.sh`: bad gateway image rollout timed out, `kubectl rollout undo` restored the Deployment, and the recovery rollout succeeded.
- Gateway HPA targets 70% of requested CPU and scales from one to three replicas.
- Ingestion drift reports are written under `/app/eval/results/drift-YYYY-MM-DD.md` and `.json` in the ingestion container.
