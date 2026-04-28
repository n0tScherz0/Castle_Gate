import sys
import traceback

try:
    print("Testing matching module imports...")

    from backend.matching.models import MatchRequest, MatchingResponse
    print("[OK] models")

    from backend.matching.utils import ensure_dirs, CACHE_DIR
    print("[OK] utils")

    from backend.matching.extractor import extract_frames
    print("[OK] extractor")

    from backend.matching.embedder import generate_embeddings
    print("[OK] embedder")

    from backend.matching.comparator import compute_similarity_matrix, find_best_alignment
    print("[OK] comparator")

    from backend.matching.scorer import compute_all_scores
    print("[OK] scorer")

    from backend.matching.classifier import classify_candidate
    print("[OK] classifier")

    from backend.matching.engine import run_matching
    print("[OK] engine")

    from backend.routes.matching import router
    print("[OK] matching route")

    print("\n=== ALL IMPORTS PASSED ===")

except Exception as e:
    print(f"\n[FAIL] {e}")
    traceback.print_exc()
    sys.exit(1)
