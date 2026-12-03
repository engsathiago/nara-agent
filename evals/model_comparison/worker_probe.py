"""Exercise real measured delegation in a disposable profile after live benchmarks."""

import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, required=True)
    args = parser.parse_args()

    from nara_cli.plugins import PluginManager
    from nara_state import SessionDB
    from run_agent import AIAgent
    from tools.delegate_tool import delegate_task

    profile = args.profile.resolve()
    config = json.loads((profile / "config.yaml").read_text(encoding="utf-8"))
    models = [row["model"] for row in config["_benchmark_inventory"]]
    manager = PluginManager()
    manager.discover_and_load()
    db = SessionDB(db_path=profile / "state.db")
    db.ensure_session("measured-parent", source="cli")
    parent = AIAgent(provider="custom", model=models[0], base_url="http://127.0.0.1:11434/v1",
                    api_key="local-eval", session_db=db, session_id="measured-parent",
                    platform="cli", enabled_toolsets=["file", "delegation"],
                    quiet_mode=True, max_iterations=2, skip_background_review=True)
    try:
        results = []
        for category in ("archive.zip-manifest.prediction", "structured.approved-order-total"):
            for repeat in range(2):
                result = json.loads(delegate_task(tasks=[{
                    "goal": f"Answer exactly ACK for {category} trial {repeat}.",
                    "task_category": category,
                }], parent_agent=parent, max_iterations=2, background=False))
                row = result["results"][0]
                results.append({"category": category, "repeat": repeat,
                                "status": row["status"], "api_calls": row.get("api_calls"),
                                "route": row.get("route"), "summary": row.get("summary")})
        print(json.dumps({"results": results}, ensure_ascii=False))
    finally:
        parent.close()
        db.close()
        manager.unload()


if __name__ == "__main__":
    main()
