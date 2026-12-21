# Reporting: render gateway state as text, Markdown, or JSON-ready dicts.
from .utils import json_dumps


def build_report(config, metrics_summary, health, cache_stats=None):
    return {
        "gateway": config.summary(),
        "routes": [{"id": r.id, "path": r.path, "methods": r.methods,
                    "upstream": r.upstream, "auth_required": r.auth_required,
                    "scopes": r.scopes} for r in config.routes],
        "upstreams": [u.to_dict() for u in config.upstreams],
        "metrics": metrics_summary,
        "health": health,
        "cache": cache_stats or {},
    }


def report_json(report):
    return json_dumps(report, indent=2)


def report_text(report):
    gw = report["gateway"]
    metrics = report["metrics"]
    lines = [
        "API Gateway Report: %s" % gw["name"],
        "=" * 60,
        "Routes: %d  Upstreams: %d  Targets: %d  API keys: %d  Consumers: %d"
        % (gw["routes"], gw["upstreams"], gw["targets"], gw["api_keys"],
           gw["consumers"]),
        "Health: %s" % report["health"].get("status", "unknown"),
        "Total requests: %d  Errors: %d  Error rate: %.2f%%"
        % (metrics["total_requests"], metrics["errors"],
           metrics["error_rate"] * 100),
        "Rate limited: %d  Cache hits: %d"
        % (metrics["rate_limited"], metrics["cache_hits"]),
        "Latency avg %.3f ms  p50 %.3f  p95 %.3f  p99 %.3f  max %.3f"
        % (metrics["latency"]["avg_ms"], metrics["latency"]["p50_ms"],
           metrics["latency"]["p95_ms"], metrics["latency"]["p99_ms"],
           metrics["latency"]["max_ms"]),
        "",
        "Routes:",
    ]
    for route in report["routes"]:
        lines.append("  %-8s %-28s -> %s%s"
                     % (",".join(route["methods"]), route["path"],
                        route["upstream"],
                        "" if route["auth_required"] else " (public)"))
    lines.append("")
    lines.append("Requests by status: %s" % metrics["by_status"])
    lines.append("Requests by route: %s" % metrics["by_route"])
    if report.get("cache"):
        lines.append("Cache: %s" % report["cache"])
    return "\n".join(lines) + "\n"


def report_markdown(report):
    gw = report["gateway"]
    metrics = report["metrics"]
    lines = [
        "# API Gateway Report — %s" % gw["name"],
        "",
        "| Metric | Value |",
        "|---|---|",
        "| Routes | %d |" % gw["routes"],
        "| Upstreams | %d |" % gw["upstreams"],
        "| Targets | %d |" % gw["targets"],
        "| Health | %s |" % report["health"].get("status", "unknown"),
        "| Total requests | %d |" % metrics["total_requests"],
        "| Errors | %d |" % metrics["errors"],
        "| Error rate | %.2f%% |" % (metrics["error_rate"] * 100),
        "| p95 latency (ms) | %.3f |" % metrics["latency"]["p95_ms"],
        "",
        "## Routes",
        "",
        "| ID | Methods | Path | Upstream | Auth |",
        "|---|---|---|---|---|",
    ]
    for route in report["routes"]:
        lines.append("| %s | %s | `%s` | %s | %s |"
                     % (route["id"], ", ".join(route["methods"]), route["path"],
                        route["upstream"],
                        "yes" if route["auth_required"] else "public"))
    lines.extend(["", "## Upstreams", ""])
    for upstream in report["upstreams"]:
        targets = ", ".join(t["url"] for t in upstream["targets"])
        lines.append("- **%s** (%s): %s"
                     % (upstream["name"], upstream["strategy"], targets))
    return "\n".join(lines) + "\n"
