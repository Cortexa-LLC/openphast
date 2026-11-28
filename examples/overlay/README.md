# Empty overlay placeholder

This directory is the default value of `PANJA_PROJECT_DIR` in
`docker-compose.yml`. It intentionally contains **no site data**.

It exists so that the compose stack has a valid — if empty — overlay to mount
when no real one has been selected. The Home Assistant component then finds no
`device_cache.json` here and falls back to its bundled example installation
(`ha_component/panja_bridge/example_device_cache.json`), which is the documented
zero-configuration behaviour.

The previous default mounted `./projects`, the *parent* of every cloned overlay.
Home Assistant looked for `device_cache.json` directly in that mount, never
found it one level down in `projects/<name>/`, and silently served example data
even when a real overlay was cloned. See
`docs/architecture/project-overlay-config.md` section 1.

To use a real overlay:

```bash
git clone <your-private-overlay-repo> projects/<name>
python3 tools/use_project.py <name>      # writes .env; compose picks it up
```

Do not add site data here — it belongs in a private overlay repo under the
gitignored `projects/` directory.
