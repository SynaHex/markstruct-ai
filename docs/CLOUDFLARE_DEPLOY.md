# Hosting MarkStruct AI Through Cloudflare

Because MarkStruct AI uses Python libraries with native C extensions (`pymupdf`, `pandas`, `lxml`), it should run as a normal FastAPI server (not inside a Cloudflare Worker), with **Cloudflare Tunnel** or **Cloudflare DNS Proxy** in front for HTTPS, custom domain routing, and protection.

## Option A: Cloudflare Tunnel (Free, No Docker, No VPS Required)

Expose your local FastAPI + Web UI server securely over HTTPS without port forwarding.

### 1. Start MarkStruct AI
```powershell
cd "d:\Markstruct AI- md converter tool"
.\.venv\Scripts\uvicorn.exe markstruct.api.app:app --app-dir src --host 127.0.0.1 --port 8000
```

### 2. Install `cloudflared` (Windows)
```powershell
winget install --id Cloudflare.cloudflared
```

### 3. Quick Temporary Public HTTPS URL (No Account Needed)
```powershell
cloudflared tunnel --url http://127.0.0.1:8000
```
Cloudflare prints a live `https://<random>.trycloudflare.com` URL pointing directly to your Web UI.

### 4. Permanent Custom Domain on Cloudflare (Recommended)
1. `cloudflared tunnel login`
2. `cloudflared tunnel create markstruct`
3. `cloudflared tunnel route dns markstruct md.yourdomain.com`
4. Create `~/.cloudflared/config.yml`:
   ```yaml
   tunnel: markstruct
   credentials-file: C:\Users\<YOU>\.cloudflared\<TUNNEL-ID>.json
   ingress:
     - hostname: md.yourdomain.com
       service: http://127.0.0.1:8000
     - service: http_status:404
   ```
5. Run `cloudflared tunnel run markstruct`

## Option B: Always-On Cloud Host + Cloudflare Proxy

1. Deploy this repository using the included [Dockerfile](../Dockerfile) on Render, Railway, Fly.io, or any Linux VPS (runs on port `8000` serving both Web UI at `/` and API at `/docs`).
2. In your Cloudflare Dashboard → **DNS**, point your domain/subdomain (e.g. `md.yourdomain.com`) to the host with **Proxy status: Proxied (orange cloud)**.
3. Set SSL/TLS mode to **Full (strict)**.
