"""Local Kura (its own code, fixture vault only) for Classy integration checks. Run with Kura's venv:
    cd <Kura repository> && uv run python <this file> <workdir>   (see README.md here)
Prints the classifier token on stdout, serves plain HTTP on 127.0.0.1:8443."""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, ".")  # run from the Kura repository
import uvicorn
from kura.app import create_app
from tests.conftest import Env, make_settings
from tests.helpers import make_token
from tests.vaultgen import build_vault, init_git

work = Path(sys.argv[1])
work.mkdir(parents=True, exist_ok=True)
vault = work / "vault"
files = build_vault(vault, work / "outside")
init_git(work / "history.git", vault)
env = Env(work, vault, work / "history.git", work / "data", work / "backups", files)
settings = make_settings(env)
app = create_app(settings, background=False)


async def main():
    async with app.router.lifespan_context(app):
        svc = app.state.services
        rid = svc.roles.create("classifier", "", {"classify"}, set())
        _, tok = make_token(app, "classy@test", roles=[rid])
        (work / "token").write_text(tok)
        (work / "files.txt").write_text("\n".join(f"{k}\t{v}" for k, v in files.items()))
        print("READY", flush=True)
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8443, log_level="warning", lifespan="off"))
        await server.serve()


asyncio.run(main())
