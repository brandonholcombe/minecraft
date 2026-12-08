# Kodloki SMP (Minecraft)

Modded Minecraft: Java Edition 1.21.1 on NeoForge for up to 10 players, on the
tow-c1 games node. Players install through the CurseForge app; instructions
and the pack download live at **https://minecraft.kodloki.io**; the server
address is **mc.kodloki.io** (default port 25565).

## Layout

| Path | What |
|---|---|
| `pack/build_pack.py` | Resolves mods + required deps from the CurseForge API, writes `pack/lock.json`, the pack zip and `k8s/pack-configmap.yaml` |
| `pack/lock.json` | Pinned project/file IDs: the source of truth for what's in the pack |
| `web/index.html` | How-to page template (`{{VERSION}}`, `{{MODLIST}}` filled in by the builder) |
| `k8s/minecraft.yaml` | Namespace, PVCs, server Deployment (`itzg/minecraft-server`) + backup sidecar (`itzg/mc-backup`) |
| `k8s/web.yaml` | nginx + Ingress for minecraft.kodloki.io |
| `k8s/sealed-secret.yaml` | `minecraft-secrets`: CF_API_KEY, RCON_PASSWORD (`scripts/reseal.sh`) |
| `k8s/argocd-application.yaml` | Applied once by hand; ArgoCD then syncs `k8s/` from GitHub |

## Changing the mod list

1. Edit `MODS` in `pack/build_pack.py` (CurseForge project IDs; the search API
   is blocked for our key, so look IDs up on the mod's CurseForge page).
   Client-only mods also go in `SERVER_SKIP` in the same file.
2. Bump `VERSION`.
3. `set -a; . ~/kodloki/.secrets/curseforge.env; set +a; python3 pack/build_pack.py`
4. Commit and push (GitHub + gitea). ArgoCD updates the page and restarts the
   server with the new pack. Tell players to re-import from minecraft.kodloki.io.

## FPVCraft (manual server copy)

FPVCraft's author disallows third-party downloads, so the CurseForge API gives
no URL for it and the server can't fetch it. Its jar must sit in
`/data/extra-mods/` on the data volume (the server copies it into `mods/` on
boot). On a FPVCraft update, download the new file from its CurseForge page,
delete the old jar and copy the new one in:
`kubectl -n minecraft cp <jar> <pod>:/data/extra-mods/ -c minecraft`, then
rebuild the pack, push, and restart the server.

## Operations

```bash
export KUBECONFIG=~/.kube/linode-config
kubectl -n minecraft exec deploy/minecraft -c minecraft -- rcon-cli whitelist add <name>
kubectl -n minecraft exec deploy/minecraft -c minecraft -- rcon-cli op <name>
kubectl -n minecraft logs deploy/minecraft -c minecraft -f
kubectl -n minecraft exec deploy/minecraft -c backup -- ls -lh /backups
```

Backups: every 6 h (skipped while nobody is online), kept 7 days, on the
`minecraft-backups` volume.

DNS (Linode, kodloki.io): `minecraft` A → ingress LB 172.232.176.47 (page);
`mc` A → games node public IP (game; Linode can't put an SRV record under a
subdomain, so the two names are separate). If the games node is ever replaced,
update `mc` (and factorio/pal/potshot).
