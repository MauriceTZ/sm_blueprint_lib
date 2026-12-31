from src.sm_blueprint_lib import load_blueprint
from src.sm_blueprint_lib.preview import preview

bp = load_blueprint("sm lib output")
print(f"size: {len(list(bp.all_parts()))}")
preview(bp)
