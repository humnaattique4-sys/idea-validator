"""Render the repeatable application Deployment/Service set consumed by Kustomize."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "k8s" / "workloads.yaml"

APPS: tuple[dict[str, Any], ...] = (
    {"name": "gateway", "image": "gateway", "port": 8000, "cpu": "100m", "mem": "192Mi", "limit_cpu": "500m", "limit_mem": "512Mi", "env": {"M2_URL": "http://profile:8000", "M3_URL": "http://orchestrator:8000", "M6_URL": "http://kb:8000", "M7_URL": "http://analyst:8000", "M8_URL": "http://ideation:8000", "M11_URL": "http://verdict:8000", "M12_URL": "http://critic:8000", "M13_URL": "http://agentops:8000", "REDIS_URL": "redis://redis:6379/0"}, "secrets": {"JWT_SECRET": "JWT_SECRET"}},
    {"name": "ui", "image": "ui", "port": 8080, "cpu": "25m", "mem": "64Mi", "limit_cpu": "200m", "limit_mem": "128Mi", "env": {"GATEWAY_URL": "/api"}},
    {"name": "profile", "image": "profile", "port": 8000, "cpu": "100m", "mem": "128Mi", "limit_cpu": "500m", "limit_mem": "512Mi", "env": {"REDIS_URL": "redis://redis:6379/0"}, "db": True},
    {"name": "orchestrator", "image": "orchestrator", "port": 8000, "cpu": "150m", "mem": "192Mi", "limit_cpu": "1", "limit_mem": "768Mi", "env": {"ORCHESTRATOR_USE_MOCKS": "false", "M6_URL": "http://kb:8000", "M7_URL": "http://analyst:8000", "M9_URL": "http://validators:8000", "M11_URL": "http://verdict:8000", "M12_URL": "http://critic:8000", "M13_URL": "http://agentops:8000"}},
    {"name": "tools", "image": "tools", "port": 8000, "cpu": "100m", "mem": "128Mi", "limit_cpu": "500m", "limit_mem": "384Mi", "env": {"REDIS_URL": "redis://redis:6379/0", "M13_URL": "http://agentops:8000"}},
    {"name": "kb", "image": "kb", "port": 8000, "cpu": "250m", "mem": "512Mi", "limit_cpu": "1", "limit_mem": "1536Mi", "env": {"REDIS_URL": "redis://redis:6379/0"}, "db": True},
    {"name": "analyst", "image": "analyst", "port": 8000, "cpu": "100m", "mem": "128Mi", "limit_cpu": "500m", "limit_mem": "384Mi", "env": {"ANALYST_CONFIG_PATH": "config/analyst.yaml", "ANALYST_USE_MOCKS": "false", "M6_URL": "http://kb:8000", "M13_URL": "http://agentops:8000"}},
    {"name": "ideation", "image": "ideation", "port": 8000, "cpu": "100m", "mem": "192Mi", "limit_cpu": "750m", "limit_mem": "512Mi", "env": {"IDEATION_CONFIG_PATH": "config/ideation.yaml", "IDEATION_USE_MOCKS": "false", "M6_URL": "http://kb:8000", "M7_URL": "http://analyst:8000", "M12_URL": "http://critic:8000", "M13_URL": "http://agentops:8000"}, "model": True},
    {"name": "validators", "image": "validators", "port": 8000, "cpu": "150m", "mem": "192Mi", "limit_cpu": "750m", "limit_mem": "768Mi", "env": {"VALIDATORS_CONFIG_PATH": "config/validators.yaml", "VALIDATORS_USE_MOCKS": "false", "M6_URL": "http://kb:8000", "M10_URL": "http://model-server:8000", "M13_URL": "http://agentops:8000"}, "db": False, "model": True},
    {"name": "model-server", "image": "model-server", "port": 8000, "cpu": "250m", "mem": "256Mi", "limit_cpu": "1", "limit_mem": "1024Mi", "env": {"SCORER_CONFIG_PATH": "config/scorer.yaml", "SCORER_USE_MOCKS": "false", "SCORER_MODEL_PATH": "/models/scorer-lora"}, "model": True, "model_secret": True},
    {"name": "verdict", "image": "verdict", "port": 8000, "cpu": "100m", "mem": "128Mi", "limit_cpu": "500m", "limit_mem": "384Mi", "env": {"VERDICT_CONFIG_PATH": "config/verdict.yaml"}},
    {"name": "critic", "image": "critic", "port": 8000, "cpu": "100m", "mem": "128Mi", "limit_cpu": "500m", "limit_mem": "384Mi", "env": {"CRITIC_CONFIG_PATH": "config/critic.yaml", "BUDGETS_CONFIG_PATH": "config/budgets.yaml", "CRITIC_USE_MOCKS": "false", "M13_URL": "http://agentops:8000"}, "model": True, "judge_secret": True},
    {"name": "agentops", "image": "agentops", "port": 8000, "cpu": "100m", "mem": "192Mi", "limit_cpu": "500m", "limit_mem": "512Mi", "env": {"TRACES_DIR": "/app/traces"}, "db": True, "traces": True},
)


def make_app(app: dict[str, Any]) -> list[dict[str, Any]]:
    name = app["name"]
    env = [{"name": key, "value": str(value)} for key, value in app.get("env", {}).items()]
    if app.get("db"):
        env.append({"name": "DATABASE_URL", "valueFrom": {"secretKeyRef": {"name": "app-secrets", "key": "DATABASE_URL"}}})
    if app.get("model") and not app.get("model_secret"):
        env.extend(
            [
                {"name": "HOSTED_MODEL_URL", "valueFrom": {"secretKeyRef": {"name": "app-secrets", "key": "HOSTED_MODEL_URL", "optional": True}}},
                {"name": "HOSTED_MODEL_API_KEY", "valueFrom": {"secretKeyRef": {"name": "app-secrets", "key": "HOSTED_MODEL_API_KEY", "optional": True}}},
            ]
        )
    if app.get("judge_secret"):
        env.extend(
            [
                {"name": "CRITIC_JUDGE_URL", "valueFrom": {"secretKeyRef": {"name": "app-secrets", "key": "CRITIC_JUDGE_URL", "optional": True}}},
                {"name": "CRITIC_JUDGE_API_KEY", "valueFrom": {"secretKeyRef": {"name": "app-secrets", "key": "CRITIC_JUDGE_API_KEY", "optional": True}}},
            ]
        )
    if name == "ideation":
        env.extend(
            [
                {"name": "IDEATION_MODEL_URL", "valueFrom": {"secretKeyRef": {"name": "app-secrets", "key": "HOSTED_MODEL_URL", "optional": True}}},
                {"name": "IDEATION_MODEL_API_KEY", "valueFrom": {"secretKeyRef": {"name": "app-secrets", "key": "HOSTED_MODEL_API_KEY", "optional": True}}},
                {"name": "IDEATION_FALLBACK_URL", "valueFrom": {"secretKeyRef": {"name": "app-secrets", "key": "HOSTED_MODEL_URL", "optional": True}}},
                {"name": "IDEATION_FALLBACK_API_KEY", "valueFrom": {"secretKeyRef": {"name": "app-secrets", "key": "HOSTED_MODEL_API_KEY", "optional": True}}},
            ]
        )
    if app.get("model_secret"):
        env.extend(
            [
                {"name": "HOSTED_MODEL_URL", "valueFrom": {"secretKeyRef": {"name": "app-secrets", "key": "HOSTED_MODEL_URL", "optional": True}}},
                {"name": "HOSTED_MODEL_API_KEY", "valueFrom": {"secretKeyRef": {"name": "app-secrets", "key": "HOSTED_MODEL_API_KEY", "optional": True}}},
            ]
        )

    mounts: list[dict[str, Any]] = []
    volumes: list[dict[str, Any]] = []
    if app.get("model"):
        mounts.append({"name": "model-weights", "mountPath": "/models", "readOnly": True})
        volumes.append({"name": "model-weights", "persistentVolumeClaim": {"claimName": "model-weights"}})
    if app.get("traces"):
        mounts.append({"name": "trace-data", "mountPath": "/app/traces"})
        volumes.append({"name": "trace-data", "persistentVolumeClaim": {"claimName": "trace-data"}})

    container: dict[str, Any] = {
        "name": name,
        "image": f"idea-validator/{app['image']}:IMAGE_SHA",
        "imagePullPolicy": "IfNotPresent",
        "ports": [{"name": "http", "containerPort": app["port"], "protocol": "TCP"}],
        "envFrom": [{"configMapRef": {"name": "service-config"}}],
        "env": env,
        "resources": {
            "requests": {"cpu": app["cpu"], "memory": app["mem"]},
            "limits": {"cpu": app["limit_cpu"], "memory": app["limit_mem"]},
        },
        "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}, "seccompProfile": {"type": "RuntimeDefault"}},
    }
    if mounts:
        container["volumeMounts"] = mounts
    probe_path = "/" if name == "ui" else "/ready"
    container["readinessProbe"] = {"httpGet": {"path": probe_path, "port": app["port"]}, "initialDelaySeconds": 5, "periodSeconds": 10, "timeoutSeconds": 3, "failureThreshold": 6}
    container["livenessProbe"] = {"httpGet": {"path": "/health" if name != "ui" else "/", "port": app["port"]}, "initialDelaySeconds": 20, "periodSeconds": 20, "timeoutSeconds": 3, "failureThreshold": 3}
    labels = {"app": name, "app.kubernetes.io/name": name}
    deployment = {
        "apiVersion": "apps/v1",
        "kind": "Deployment",
        "metadata": {"name": name, "namespace": "idea-validator", "labels": labels},
        "spec": {
            "replicas": 1,
            "strategy": {"type": "RollingUpdate", "rollingUpdate": {"maxUnavailable": 0, "maxSurge": 1}},
            "selector": {"matchLabels": {"app": name}},
            "template": {
                "metadata": {"labels": labels},
                "spec": {
                    "automountServiceAccountToken": False,
                    "securityContext": {
                        "runAsNonRoot": True,
                        "runAsUser": {"ui": 101, "gateway": 999, "kb": 999}.get(name, 1000),
                        "fsGroup": 1000,
                        "seccompProfile": {"type": "RuntimeDefault"},
                    },
                    "containers": [container],
                    **({"volumes": volumes} if volumes else {}),
                },
            },
        },
    }
    service = {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {"name": name, "namespace": "idea-validator", "labels": labels},
        "spec": {"type": "ClusterIP", "selector": {"app": name}, "ports": [{"name": "http", "port": app["port"], "targetPort": "http", "protocol": "TCP"}]},
    }
    return [deployment, service]


def render() -> str:
    docs = [obj for app in APPS for obj in make_app(app)]
    return yaml.safe_dump_all(docs, sort_keys=False, explicit_start=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = render()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != output:
            raise SystemExit("k8s/workloads.yaml is stale; run python scripts/render_k8s_workloads.py")
    else:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(output, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
