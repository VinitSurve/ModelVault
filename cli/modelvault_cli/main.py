"""ModelVault Typer CLI."""

from __future__ import annotations

import json
import pathlib
import platform
import sys
import time
from typing import Optional

import typer
from rich.console import Console
from rich.progress import BarColumn, DownloadColumn, Progress, TextColumn, TransferSpeedColumn
from rich.table import Table

from modelvault_cli import __version__
from modelvault_cli.client import ModelVaultClient, ModelVaultClientError
from modelvault_cli.config import ClientConfig, config_path, delete_api_key, load_api_key, store_api_key
from modelvault_cli.mac_runtime import (
    detect_metal_device,
    find_mac_llama_binary,
    get_mac_memory_snapshot,
    load_runtime_state,
    mac_chat_stream,
    mac_load_model,
    mac_unload_model,
)

app = typer.Typer(help="ModelVault — personal centralized AI model repository & hybrid inference CLI.")
server_app = typer.Typer(help="Windows server connection & status.")
models_app = typer.Typer(help="Model library management.")
inference_app = typer.Typer(help="Hybrid inference (mac-local & pc-remote).")
devices_app = typer.Typer(help="Device management.")
keys_app = typer.Typer(help="API key lifecycle management.")
projects_app = typer.Typer(help="Project management.")

app.add_typer(server_app, name="server")
app.add_typer(models_app, name="models")
app.add_typer(inference_app, name="inference")
app.add_typer(devices_app, name="devices")
app.add_typer(keys_app, name="keys")
app.add_typer(projects_app, name="projects")

console = Console()


def _client() -> ModelVaultClient:
    return ModelVaultClient(ClientConfig.load())


def _fmt_bytes(n: int | None) -> str:
    if n is None:
        return "-"
    v = float(n)
    for u in ("B", "KiB", "MiB", "GiB", "TiB"):
        if v < 1024 or u == "TiB":
            return f"{v:.2f} {u}" if u != "B" else f"{int(v)} B"
        v /= 1024
    return str(n)


def _die(err: Exception) -> None:
    console.print(f"[red]Error:[/red] {err}")
    raise typer.Exit(code=1)


@app.command()
def status(as_json: bool = typer.Option(False, "--json", help="Output JSON")) -> None:
    """Show combined Windows server and Mac-local runtime status."""
    cfg = ClientConfig.load()
    local_state = load_runtime_state()
    mac_mem = get_mac_memory_snapshot()
    srv_status = None
    srv_error = None
    if cfg.server_url:
        try:
            srv_status = _client().status()
        except ModelVaultClientError as exc:
            srv_error = f"{exc.code}: {exc.message}"
    payload = {
        "cli_version": __version__,
        "configured_server": cfg.server_url or None,
        "server_online": srv_status is not None,
        "server_error": srv_error,
        "server_status": srv_status,
        "mac_local_runtime": local_state,
        "mac_memory": mac_mem,
    }
    if as_json:
        typer.echo(json.dumps(payload, indent=2))
        return
    console.print(f"[bold]ModelVault CLI[/bold] v{__version__}")
    if srv_status:
        srv_label = "[green]online[/green]"
    else:
        reason = srv_error or "no url"
        srv_label = f"[red]offline[/red] ({reason})"
    console.print(f"Server: {cfg.server_url or '(not configured)'} — {srv_label}")
    if srv_status:
        mem = srv_status["system"]["memory"]
        console.print(f"  PC RAM free: {_fmt_bytes(mem['available_bytes'])} / {_fmt_bytes(mem['total_bytes'])} | Active PC model: {srv_status['inference'].get('active_model_slug') or 'none'}")
    console.print(f"Mac memory free: {_fmt_bytes(mac_mem['available_bytes'])} / {_fmt_bytes(mac_mem['total_bytes'])} | Swap used: {mac_mem['swap_used_mb']} MiB")
    console.print(f"Mac-local loaded model: {local_state['model_slug'] if local_state else 'none'}")


@server_app.command("connect")
def server_connect(
    url: str = typer.Option(..., "--url", prompt=True, help="Server URL, e.g. https://192.168.0.108:8443"),
    api_key: Optional[str] = typer.Option(None, "--api-key", help="API key (stored securely in OS keychain)"),
    api_key_stdin: bool = typer.Option(False, "--api-key-stdin", help="Read API key from stdin to avoid shell history/argv exposure"),
    ca_cert: str = typer.Option("", "--ca-cert", help="Path to local server CA/cert PEM"),
    llama_bin: str = typer.Option("", "--llama-bin", help="Path to local llama-server binary for Mode A"),
    streams: int = typer.Option(4, "--streams", min=1, max=16),
) -> None:
    """Pair this client with a ModelVault server and store API key in OS keychain."""
    if api_key_stdin:
        key_val = sys.stdin.read().strip()
        if not key_val:
            _die(ValueError("No API key received on stdin."))
    elif api_key is not None:
        key_val = api_key.strip()
    else:
        key_val = typer.prompt("API key", hide_input=True).strip()
    if not key_val:
        _die(ValueError("API key cannot be empty."))
    cfg = ClientConfig.load()
    cfg.server_url = url.rstrip("/")
    cfg.ca_cert_path = ca_cert
    cfg.llama_server_bin = llama_bin or cfg.llama_server_bin
    cfg.transfer_streams = streams
    cfg.verify_tls = True
    try:
        client = ModelVaultClient(cfg, api_key=key_val)
        st = client.status()
    except ModelVaultClientError as exc:
        _die(exc)
    cfg.save()
    store_api_key(key_val)
    console.print(f"[green]Connected[/green] to {cfg.server_url} (server v{st['version']}). Key saved securely in OS keychain; config saved to {config_path()}.")


@server_app.command("disconnect")
def server_disconnect() -> None:
    """Remove stored API key from OS keychain and clear server URL."""
    delete_api_key()
    cfg = ClientConfig.load()
    cfg.server_url = ""
    cfg.save()
    console.print("Disconnected and removed API key from OS keychain.")


@server_app.command("status")
def server_status(as_json: bool = typer.Option(False, "--json")) -> None:
    """Show detailed Windows server telemetry and status."""
    try:
        st = _client().status()
    except ModelVaultClientError as exc:
        _die(exc)
    if as_json:
        typer.echo(json.dumps(st, indent=2))
        return
    console.print_json(data=st)


@models_app.command("list")
def models_list(
    search: str = typer.Option("", "--search"),
    fmt: str = typer.Option("", "--format"),
    mode: str = typer.Option("", "--mode"),
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """List models stored in the central Windows repository."""
    try:
        data = _client().list_models(search=search, format=fmt, mode=mode)
    except ModelVaultClientError as exc:
        _die(exc)
    if as_json:
        typer.echo(json.dumps(data, indent=2))
        return
    table = Table(title=f"ModelVault Library ({data['total']})")
    table.add_column("Slug")
    table.add_column("Display Name")
    table.add_column("Format")
    table.add_column("Quant")
    table.add_column("Size")
    table.add_column("Modes")
    for m in data["items"]:
        v = m["versions"][0] if m["versions"] else None
        modes = ", ".join(c["target_mode"] for c in (v["compatibility"] if v else []) if c["is_supported"])
        table.add_row(m["slug"], m["display_name"], v["format"] if v else "-", v["quantization"] if v else "-", _fmt_bytes(v["total_size_bytes"]) if v else "-", modes or "none")
    console.print(table)


@models_app.command("search")
def models_search(query: str, as_json: bool = typer.Option(False, "--json")) -> None:
    """Search models by keyword."""
    models_list(search=query, fmt="", mode="", as_json=as_json)


@models_app.command("inspect")
def models_inspect(model_id: str, as_json: bool = typer.Option(False, "--json")) -> None:
    """Inspect full metadata, versions, hashes, and compatibility."""
    try:
        data = _client().get_model(model_id)
    except ModelVaultClientError as exc:
        _die(exc)
    if as_json:
        typer.echo(json.dumps(data, indent=2))
        return
    console.print_json(data=data)


@models_app.command("register")
def models_register(
    slug: str = typer.Option(..., "--slug"),
    display_name: str = typer.Option(..., "--name"),
    file_path: str = typer.Option(..., "--file", help="Path relative to Windows MODELVAULT_STORAGE_DIR"),
    version_tag: str = typer.Option("v1", "--version"),
    provider: str = typer.Option("local", "--provider"),
    source_ref: str = typer.Option("", "--source-ref"),
    license_name: str = typer.Option("", "--license"),
    description: str = typer.Option("", "--description"),
) -> None:
    """Register a manually ingested model file on the Windows server."""
    try:
        res = _client().register_model({
            "slug": slug,
            "display_name": display_name,
            "version_tag": version_tag,
            "source_provider": provider,
            "source_ref": source_ref,
            "license": license_name,
            "description": description,
            "files": [{"relative_path": file_path, "role": "weights"}],
        })
    except ModelVaultClientError as exc:
        _die(exc)
    console.print(f"[green]Registered[/green] {res['slug']} ({res['id']})")


@models_app.command("verify")
def models_verify(model_id: str, as_json: bool = typer.Option(False, "--json")) -> None:
    """Re-verify SHA-256 integrity of model files on the Windows server."""
    try:
        res = _client().verify_model(model_id)
    except ModelVaultClientError as exc:
        _die(exc)
    if as_json:
        typer.echo(json.dumps(res, indent=2))
        return
    console.print_json(data=res)


@models_app.command("remove")
def models_remove(
    model_id: str,
    delete_files: bool = typer.Option(False, "--delete-files", help="Also delete managed files on Windows"),
    yes: bool = typer.Option(False, "--yes", help="Confirm deletion"),
) -> None:
    """Remove a model registration (and optionally delete managed files with confirmation)."""
    if delete_files and not yes:
        typer.confirm("Permanently delete managed weight files on the Windows server?", abort=True)
        yes = True
    try:
        res = _client().delete_model(model_id, delete_files=delete_files, confirm=yes)
    except ModelVaultClientError as exc:
        _die(exc)
    console.print_json(data=res)


@inference_app.command("modes")
def inference_modes(
    model_id: str = typer.Option(..., "--model-id"),
    preference: str = typer.Option("auto", "--preference"),
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Recommend or evaluate inference modes for a model."""
    cfg = ClientConfig.load()
    mac_mem = get_mac_memory_snapshot()
    llama_bin = find_mac_llama_binary(cfg.llama_server_bin)
    try:
        res = _client().recommend_modes({
            "model_id": model_id,
            "preference": preference,
            "mac_available_bytes": mac_mem["available_bytes"],
            "mac_pressure_free_pct": mac_mem["mem_free_pct"],
            "mac_runtime_available": bool(llama_bin),
        })
    except ModelVaultClientError as exc:
        _die(exc)
    if as_json:
        typer.echo(json.dumps(res, indent=2))
        return
    console.print(f"[bold]Recommended:[/bold] {res['recommended_mode'] or 'none'}")
    console.print(f"Reason: {res['explanation']}")


@inference_app.command("load")
def inference_load(
    model_id: str,
    mode: str = typer.Option("auto", "--mode", help="auto | mac-local | pc-remote"),
    context_size: int = typer.Option(2048, "--ctx"),
) -> None:
    """Load a model into Mac-local RAM (Mode A) or Windows PC CPU (Mode B)."""
    cfg = ClientConfig.load()
    client = _client()
    chosen = mode
    if mode == "auto":
        mac_mem = get_mac_memory_snapshot()
        rec = client.recommend_modes({
            "model_id": model_id,
            "preference": "auto",
            "mac_available_bytes": mac_mem["available_bytes"],
            "mac_pressure_free_pct": mac_mem["mem_free_pct"],
            "mac_runtime_available": bool(find_mac_llama_binary(cfg.llama_server_bin)),
            "context_size": context_size,
        })
        chosen = rec["recommended_mode"]
        console.print(f"[cyan]Auto selector:[/cyan] {chosen} — {rec['explanation']}")
        if not chosen:
            raise typer.Exit(code=1)

    if chosen == "pc-remote":
        try:
            st = client.load_remote(model_id, context_size=context_size)
        except ModelVaultClientError as exc:
            _die(exc)
        console.print(f"[green]Loaded on Windows PC CPU[/green]: {st['active_model_slug']} ({st['load_duration_s']} s)")
        return

    if chosen == "mac-local":
        try:
            model = client.get_model(model_id)
            ver = model["versions"][0]
            wf = next(f for f in ver["files"] if f["role"] == "weights")
        except Exception as exc:
            _die(exc)
        console.print(f"Loading [bold]{model['slug']}[/bold] ({_fmt_bytes(wf['size_bytes'])}) temporarily into Mac RAM (no persistent weight file saved)...")
        with Progress(TextColumn("{task.description}"), BarColumn(), DownloadColumn(), TransferSpeedColumn(), console=console) as prog:
            task = prog.add_task("Streaming", total=wf["size_bytes"])
            def cb(done: int, total: int, bps: float) -> None:
                prog.update(task, completed=done)
            try:
                state = mac_load_model(
                    cfg,
                    model_id=model["id"],
                    model_slug=model["slug"],
                    file_id=wf["id"],
                    total_size=wf["size_bytes"],
                    expected_sha256=wf["sha256"],
                    context_size=context_size,
                    progress_cb=cb,
                )
            except Exception as exc:
                _die(exc)
        console.print(f"[green]Ready on Mac M5[/green]: {state['metal_device'] or 'llama-server'} | Transfer: {state['transfer']['mbytes_per_s']} MiB/s | Load: {state['load_time_s']} s | RSS: {_fmt_bytes(state['process_rss_bytes'])}")
        return

    _die(ValueError(f"Unknown mode: {mode}"))


@inference_app.command("unload")
def inference_unload(mode: str = typer.Option("all", "--mode", help="all | mac-local | pc-remote")) -> None:
    """Unload active model and release memory / RAM disk."""
    if mode in ("all", "mac-local"):
        res = mac_unload_model()
        console.print(f"Mac-local unload: {res}")
    if mode in ("all", "pc-remote"):
        try:
            st = _client().unload_remote()
            console.print(f"PC-remote unload: {st['state']}")
        except ModelVaultClientError as exc:
            console.print(f"[yellow]PC-remote unload skipped:[/yellow] {exc.message}")


@inference_app.command("chat")
def inference_chat(
    prompt: str = typer.Option(..., "--prompt", "-p"),
    mode: str = typer.Option("auto", "--mode", help="auto | mac-local | pc-remote"),
    model_id: Optional[str] = typer.Option(None, "--model-id"),
    max_tokens: int = typer.Option(256, "--max-tokens"),
    temperature: float = typer.Option(0.2, "--temperature"),
) -> None:
    """Send a chat prompt with real-time token streaming."""
    cfg = ClientConfig.load()
    local_state = load_runtime_state()
    chosen = mode
    if mode == "auto":
        chosen = "mac-local" if local_state else "pc-remote"
    payload = {"messages": [{"role": "user", "content": prompt}], "max_tokens": max_tokens, "temperature": temperature}
    t0 = time.perf_counter()
    ttft = None
    timings = None
    try:
        if chosen == "mac-local":
            stream = mac_chat_stream(cfg, payload)
        else:
            if model_id:
                payload["model_id"] = model_id
            stream = _client().remote_chat_stream(payload)
        for obj in stream:
            if "error" in obj:
                raise RuntimeError(str(obj["error"]))
            if "timings" in obj:
                timings = obj["timings"]
            choices = obj.get("choices") or []
            if choices:
                delta = (choices[0].get("delta") or {}).get("content") or ""
                if delta:
                    if ttft is None:
                        ttft = time.perf_counter() - t0
                    console.print(delta, end="", markup=False)
        console.print()
    except Exception as exc:
        _die(exc)
    total = time.perf_counter() - t0
    gen_tps = f"{timings['predicted_per_second']:.1f} tok/s" if timings and "predicted_per_second" in timings else "n/a"
    console.print(f"\n[dim]mode={chosen} ttft={ttft:.3f}s total={total:.3f}s speed={gen_tps}[/dim]" if ttft else f"\n[dim]mode={chosen} total={total:.3f}s[/dim]")


@inference_app.command("benchmark")
def inference_benchmark(mode: str = typer.Option("mac-local", "--mode")) -> None:
    """Run a quick 3-prompt latency & generation speed benchmark against the active model."""
    prompts = [
        "Explain why TCP uses a three-way handshake in two sentences.",
        "List three primary colors as a JSON array.",
        "What is 16 minus 4 divided by 3?",
    ]
    for p in prompts:
        inference_chat(prompt=p, mode=mode, model_id=None, max_tokens=96, temperature=0.0)


@devices_app.command("list")
def devices_list(as_json: bool = typer.Option(False, "--json")) -> None:
    data = _client().list_devices()
    if as_json:
        typer.echo(json.dumps(data, indent=2))
        return
    table = Table(title="Devices")
    table.add_column("ID"); table.add_column("Name"); table.add_column("Platform"); table.add_column("Status"); table.add_column("Last Seen")
    for d in data["items"]:
        table.add_row(d["id"][:8], d["name"], f"{d['platform']}/{d['arch']}", d["status"], d["last_seen_at"] or "-")
    console.print(table)


@devices_app.command("register")
def devices_register(name: str, platform_name: str = typer.Option(..., "--platform"), arch: str = typer.Option("", "--arch")) -> None:
    console.print_json(data=_client().register_device(name, platform_name, arch))


@devices_app.command("revoke")
def devices_revoke(device_id: str) -> None:
    console.print_json(data=_client().revoke_device(device_id))


@projects_app.command("list")
def projects_list(as_json: bool = typer.Option(False, "--json")) -> None:
    data = _client().list_projects()
    if as_json:
        typer.echo(json.dumps(data, indent=2))
        return
    console.print_json(data=data)


@projects_app.command("create")
def projects_create(name: str, description: str = typer.Option("", "--description")) -> None:
    console.print_json(data=_client().create_project(name, description))


@keys_app.command("list")
def keys_list(as_json: bool = typer.Option(False, "--json")) -> None:
    data = _client().list_keys()
    if as_json:
        typer.echo(json.dumps(data, indent=2))
        return
    table = Table(title="API Keys")
    table.add_column("Prefix"); table.add_column("Name"); table.add_column("Device"); table.add_column("Project"); table.add_column("Status"); table.add_column("Scopes")
    for k in data["items"]:
        table.add_row(k["prefix"], k["name"], k["device_name"], k["project_name"], k["status"], ",".join(k["scopes"]))
    console.print(table)


@keys_app.command("create")
def keys_create(
    device_id: str = typer.Option(..., "--device"),
    project_id: str = typer.Option(..., "--project"),
    scopes: str = typer.Option("status:read,models:list,models:read,inference:run", "--scopes"),
    name: str = typer.Option("", "--name"),
    expires_in_days: Optional[int] = typer.Option(None, "--expires-days"),
) -> None:
    res = _client().create_key(device_id, project_id, [s.strip() for s in scopes.split(",") if s.strip()], name=name, expires_in_days=expires_in_days)
    console.print_json(data=res)
    console.print("[yellow]Save plaintext_key now — it will never be shown again.[/yellow]")


@keys_app.command("rotate")
def keys_rotate(key_id: str, keep_previous: bool = typer.Option(False, "--keep-previous")) -> None:
    res = _client().rotate_key(key_id, revoke_previous=not keep_previous)
    console.print_json(data=res)
    console.print("[yellow]Save the new plaintext_key now — it will never be shown again.[/yellow]")


@keys_app.command("revoke")
def keys_revoke(key_id: str) -> None:
    console.print_json(data=_client().revoke_key(key_id))


@app.command()
def diagnostics() -> None:
    """Print local Mac and remote Windows diagnostics."""
    cfg = ClientConfig.load()
    llama_bin = find_mac_llama_binary(cfg.llama_server_bin)
    info = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "config_path": str(config_path()),
        "api_key_in_keychain": bool(load_api_key()),
        "mac_memory": get_mac_memory_snapshot(),
        "llama_server_bin": llama_bin,
        "metal_device": detect_metal_device(llama_bin) if llama_bin else "",
        "mac_local_state": load_runtime_state(),
    }
    if cfg.server_url:
        try:
            info["server_health"] = _client().health()
            info["server_status"] = _client().status()
        except ModelVaultClientError as exc:
            info["server_error"] = {"code": exc.code, "message": exc.message}
    console.print_json(data=info)


@app.command()
def doctor() -> None:
    """Run actionable environment health checks."""
    cfg = ClientConfig.load()
    checks = []
    checks.append(("Config file exists", config_path().is_file(), str(config_path())))
    checks.append(("API key configured securely", bool(load_api_key()), "OS keychain / MODELVAULT_API_KEY"))
    llama_bin = find_mac_llama_binary(cfg.llama_server_bin)
    checks.append(("Local llama-server binary", bool(llama_bin), llama_bin or "not found"))
    if llama_bin and platform.system() == "Darwin":
        metal = detect_metal_device(llama_bin)
        checks.append(("Metal GPU detected", bool(metal), metal or "not detected"))
    if cfg.server_url:
        try:
            _client().health()
            checks.append(("Windows server reachable", True, cfg.server_url))
            _client().status()
            checks.append(("API authentication valid", True, "status:read OK"))
        except ModelVaultClientError as exc:
            checks.append(("Windows server check", False, f"{exc.code}: {exc.message}"))
    else:
        checks.append(("Windows server configured", False, "run `modelvault server connect`"))

    table = Table(title="ModelVault Doctor")
    table.add_column("Check"); table.add_column("Result"); table.add_column("Detail")
    all_ok = True
    for name, ok, detail in checks:
        all_ok = all_ok and ok
        table.add_row(name, "[green]PASS[/green]" if ok else "[red]FAIL[/red]", detail)
    console.print(table)
    if not all_ok:
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
