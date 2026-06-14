# OSS개발 과제: 스트리밍 알고리즘 2종 구현 및 비교
# 선택 알고리즘: Bloom Filter, Count-Min Sketch
# 데이터셋: MovieLens 1M ratings.dat

import os
import zipfile
import urllib.request
import hashlib
import random
import time
import tracemalloc
import csv
from array import array

DATA_URL = "https://files.grouplens.org/datasets/movielens/ml-1m.zip"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
RESULT_DIR = os.path.join(BASE_DIR, "results")
ZIP_PATH = os.path.join(DATA_DIR, "ml-1m.zip")
RATING_PATH = os.path.join(DATA_DIR, "ml-1m", "ratings.dat")

# 실험 파라미터
BLOOM_CONFIGS = [
    # bit_size, hash_count
    (5_000_000, 3),
    (10_000_000, 5),
    (20_000_000, 7),
]

CMS_CONFIGS = [
    # width, depth
    (1_000, 3),
    (5_000, 5),
    (10_000, 7),
]

RANDOM_SEED = 4
TEST_QUERY_COUNT = 20_000


def prepare_dirs():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(RESULT_DIR, exist_ok=True)


def download_dataset():
    """MovieLens 1M 데이터셋을 다운로드하고 압축을 푼다."""
    prepare_dirs()

    if os.path.exists(RATING_PATH):
        print("[OK] ratings.dat 파일이 이미 있습니다.")
        return

    print("[INFO] MovieLens 1M 데이터셋 다운로드 중...")
    print("      인터넷이 막혀 있으면 아래 주소에서 직접 받아 data 폴더에 넣어도 됩니다.")
    print("     ", DATA_URL)

    urllib.request.urlretrieve(DATA_URL, ZIP_PATH)

    print("[INFO] 압축 해제 중...")
    with zipfile.ZipFile(ZIP_PATH, "r") as z:
        z.extractall(DATA_DIR)

    if not os.path.exists(RATING_PATH):
        raise FileNotFoundError("ratings.dat 파일을 찾을 수 없습니다.")


def stream_ratings(path=RATING_PATH):
    """ratings.dat을 한 줄씩 읽어서 스트림처럼 반환한다."""
    with open(path, "r", encoding="latin-1") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            user_id, movie_id, rating, timestamp = line.split("::")
            yield int(user_id), int(movie_id), float(rating), int(timestamp)


def pair_key(user_id, movie_id):
    return f"{user_id}:{movie_id}"


def hash_positions(key, mod, hash_count):
    """하나의 해시값에서 여러 위치를 만들어낸다."""
    b = str(key).encode("utf-8")
    digest = hashlib.md5(b).digest()
    h1 = int.from_bytes(digest[:8], "little")
    h2 = int.from_bytes(digest[8:], "little")
    if h2 == 0:
        h2 = 1

    for i in range(hash_count):
        yield (h1 + i * h2) % mod


class BloomFilter:
    def __init__(self, bit_size, hash_count):
        self.bit_size = bit_size
        self.hash_count = hash_count
        self.bits = bytearray((bit_size + 7) // 8)

    def _set_bit(self, pos):
        self.bits[pos // 8] |= 1 << (pos % 8)

    def _get_bit(self, pos):
        return (self.bits[pos // 8] >> (pos % 8)) & 1

    def add(self, key):
        for pos in hash_positions(key, self.bit_size, self.hash_count):
            self._set_bit(pos)

    def contains(self, key):
        for pos in hash_positions(key, self.bit_size, self.hash_count):
            if self._get_bit(pos) == 0:
                return False
        return True

    def memory_mb(self):
        return len(self.bits) / (1024 * 1024)


class CountMinSketch:
    def __init__(self, width, depth):
        self.width = width
        self.depth = depth
        self.table = [array("I", [0]) * width for _ in range(depth)]

    def add(self, key, count=1):
        for row_idx, pos in enumerate(hash_positions(key, self.width, self.depth)):
            self.table[row_idx][pos] += count

    def estimate(self, key):
        values = []
        for row_idx, pos in enumerate(hash_positions(key, self.width, self.depth)):
            values.append(self.table[row_idx][pos])
        return min(values)

    def memory_mb(self):
        total = 0
        for row in self.table:
            total += row.buffer_info()[1] * row.itemsize
        return total / (1024 * 1024)


def make_ground_truth():
    """정확한 결과를 별도로 계산한다. 이 값과 스트리밍 알고리즘 결과를 비교한다."""
    print("[INFO] Ground Truth 계산 중...")
    pair_set = set()
    movie_count = {}
    users = set()
    movies = set()
    total = 0

    for user_id, movie_id, rating, timestamp in stream_ratings():
        key = pair_key(user_id, movie_id)
        pair_set.add(key)
        movie_count[movie_id] = movie_count.get(movie_id, 0) + 1
        users.add(user_id)
        movies.add(movie_id)
        total += 1

    print(f"[OK] 전체 레코드 수: {total:,}")
    print(f"[OK] 고유 사용자 수: {len(users):,}")
    print(f"[OK] 고유 영화 수: {len(movies):,}")
    print(f"[OK] 고유 사용자-영화 쌍 수: {len(pair_set):,}")

    return {
        "pair_set": pair_set,
        "movie_count": movie_count,
        "users": list(users),
        "movies": list(movies),
        "total": total,
    }


def make_negative_queries(pair_set, users, movies, n):
    """실제로 존재하지 않는 user:movie 쌍을 만들어 Bloom Filter의 False Positive를 측정한다."""
    negatives = []
    tried = 0
    while len(negatives) < n and tried < n * 50:
        u = random.choice(users)
        m = random.choice(movies)
        key = pair_key(u, m)
        if key not in pair_set:
            negatives.append(key)
        tried += 1

    if len(negatives) < n:
        print("[WARN] negative query 수가 부족해서 가능한 만큼만 사용합니다.")

    return negatives


def run_bloom_filter_experiments(gt):
    print("\n[실험] Bloom Filter")
    random.seed(RANDOM_SEED)
    pair_set = gt["pair_set"]
    users = gt["users"]
    movies = gt["movies"]

    negative_queries = make_negative_queries(pair_set, users, movies, TEST_QUERY_COUNT)
    positive_queries = random.sample(list(pair_set), min(TEST_QUERY_COUNT, len(pair_set)))

    results = []

    for bit_size, hash_count in BLOOM_CONFIGS:
        print(f"- bit_size={bit_size:,}, hash_count={hash_count}")

        tracemalloc.start()
        start = time.perf_counter()

        bf = BloomFilter(bit_size, hash_count)
        insert_count = 0
        for user_id, movie_id, rating, timestamp in stream_ratings():
            bf.add(pair_key(user_id, movie_id))
            insert_count += 1

        build_time = time.perf_counter() - start
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        q_start = time.perf_counter()
        false_positive = 0
        for key in negative_queries:
            if bf.contains(key):
                false_positive += 1

        false_negative = 0
        for key in positive_queries:
            if not bf.contains(key):
                false_negative += 1
        query_time = time.perf_counter() - q_start

        fpr = false_positive / len(negative_queries) if negative_queries else 0

        row = {
            "bit_size": bit_size,
            "hash_count": hash_count,
            "insert_count": insert_count,
            "test_query_count": len(negative_queries),
            "false_positive": false_positive,
            "false_positive_rate": fpr,
            "false_negative": false_negative,
            "algorithm_memory_mb": bf.memory_mb(),
            "tracemalloc_peak_mb": peak / (1024 * 1024),
            "build_time_sec": build_time,
            "query_time_sec": query_time,
        }
        results.append(row)

        print(f"  FPR={fpr:.6f}, memory={bf.memory_mb():.2f}MB, build={build_time:.2f}s")

    return results


def run_cms_experiments(gt):
    print("\n[실험] Count-Min Sketch")
    movie_count = gt["movie_count"]
    results = []

    for width, depth in CMS_CONFIGS:
        print(f"- width={width:,}, depth={depth}")

        tracemalloc.start()
        start = time.perf_counter()

        cms = CountMinSketch(width, depth)
        item_count = 0
        for user_id, movie_id, rating, timestamp in stream_ratings():
            cms.add(movie_id)
            item_count += 1

        build_time = time.perf_counter() - start
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        q_start = time.perf_counter()
        errors = []
        relative_errors = []
        max_error = 0

        for movie_id, true_count in movie_count.items():
            estimated = cms.estimate(movie_id)
            error = estimated - true_count
            errors.append(abs(error))
            relative_errors.append(abs(error) / true_count)
            if abs(error) > max_error:
                max_error = abs(error)

        query_time = time.perf_counter() - q_start
        mae = sum(errors) / len(errors)
        avg_rel_error = sum(relative_errors) / len(relative_errors)

        row = {
            "width": width,
            "depth": depth,
            "item_count": item_count,
            "unique_movie_count": len(movie_count),
            "mae": mae,
            "avg_relative_error": avg_rel_error,
            "max_error": max_error,
            "algorithm_memory_mb": cms.memory_mb(),
            "tracemalloc_peak_mb": peak / (1024 * 1024),
            "build_time_sec": build_time,
            "query_time_sec": query_time,
        }
        results.append(row)

        print(f"  MAE={mae:.4f}, avg_rel_error={avg_rel_error:.6f}, memory={cms.memory_mb():.2f}MB, build={build_time:.2f}s")

    return results


def save_csv(filename, rows):
    if not rows:
        return
    path = os.path.join(RESULT_DIR, filename)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print("[SAVE]", path)


def try_make_plots(bloom_rows, cms_rows):
    try:
        import matplotlib.pyplot as plt
    except Exception:
        print("[WARN] matplotlib이 없어 그래프는 생략합니다.")
        return

    # Bloom Filter False Positive Rate
    labels = [f"{r['bit_size']//1_000_000}M/{r['hash_count']}" for r in bloom_rows]
    values = [r["false_positive_rate"] for r in bloom_rows]
    plt.figure()
    plt.bar(labels, values)
    plt.title("Bloom Filter False Positive Rate")
    plt.xlabel("bit size / hash count")
    plt.ylabel("False Positive Rate")
    plt.tight_layout()
    plt.savefig(os.path.join(RESULT_DIR, "bloom_fpr.png"), dpi=150)
    plt.close()

    # Count-Min Sketch MAE
    labels = [f"{r['width']}/{r['depth']}" for r in cms_rows]
    values = [r["mae"] for r in cms_rows]
    plt.figure()
    plt.bar(labels, values)
    plt.title("Count-Min Sketch MAE")
    plt.xlabel("width / depth")
    plt.ylabel("MAE")
    plt.tight_layout()
    plt.savefig(os.path.join(RESULT_DIR, "cms_mae.png"), dpi=150)
    plt.close()

    # Memory comparison
    labels = [f"BF {r['bit_size']//1_000_000}M/{r['hash_count']}" for r in bloom_rows]
    labels += [f"CMS {r['width']}/{r['depth']}" for r in cms_rows]
    values = [r["algorithm_memory_mb"] for r in bloom_rows] + [r["algorithm_memory_mb"] for r in cms_rows]
    plt.figure(figsize=(9, 4))
    plt.bar(labels, values)
    plt.title("Algorithm Memory Usage")
    plt.xlabel("algorithm / parameter")
    plt.ylabel("Memory (MB)")
    plt.xticks(rotation=30, ha="right")
    plt.tight_layout()
    plt.savefig(os.path.join(RESULT_DIR, "memory_compare.png"), dpi=150)
    plt.close()

    # Time comparison
    labels = [f"BF {r['bit_size']//1_000_000}M/{r['hash_count']}" for r in bloom_rows]
    labels += [f"CMS {r['width']}/{r['depth']}" for r in cms_rows]
    values = [r["build_time_sec"] for r in bloom_rows] + [r["build_time_sec"] for r in cms_rows]
    plt.figure(figsize=(9, 4))
    plt.bar(labels, values)
    plt.title("Build Time Comparison")
    plt.xlabel("algorithm / parameter")
    plt.ylabel("Time (sec)")
    plt.xticks(rotation=30, ha="right")
    plt.tight_layout()
    plt.savefig(os.path.join(RESULT_DIR, "time_compare.png"), dpi=150)
    plt.close()

    print("[SAVE] 그래프 이미지 저장 완료")


def make_markdown_report(gt, bloom_rows, cms_rows):
    best_bloom = min(bloom_rows, key=lambda r: r["false_positive_rate"])
    best_cms = min(cms_rows, key=lambda r: r["mae"])

    path = os.path.join(RESULT_DIR, "report_results.md")

    def f6(x):
        return f"{x:.6f}"

    with open(path, "w", encoding="utf-8") as f:
        f.write("# 스트리밍 알고리즘 2종 구현 및 정확도-메모리 트레이드오프 분석\n\n")
        f.write("## 1. 데이터셋 설명\n")
        f.write("본 과제에서는 MovieLens 1M 데이터셋의 ratings.dat 파일을 사용하였다. ")
        f.write("해당 데이터는 사용자 ID, 영화 ID, 평점, 시간 정보로 구성되어 있으며 사용자-영화 평점 로그를 스트리밍 데이터처럼 한 줄씩 읽어 처리하였다.\n\n")
        f.write(f"- 전체 레코드 수: {gt['total']:,}\n")
        f.write(f"- 고유 사용자 수: {len(gt['users']):,}\n")
        f.write(f"- 고유 영화 수: {len(gt['movies']):,}\n")
        f.write(f"- 고유 사용자-영화 쌍 수: {len(gt['pair_set']):,}\n\n")

        f.write("## 2. 선택한 알고리즘 개요\n")
        f.write("### 2.1 Bloom Filter\n")
        f.write("Bloom Filter는 여러 개의 해시 함수를 이용해 원소의 포함 여부를 근사적으로 판단하는 자료구조이다. ")
        f.write("메모리를 적게 사용하지만, 실제로 존재하지 않는 원소를 존재한다고 판단하는 False Positive가 발생할 수 있다.\n\n")
        f.write("### 2.2 Count-Min Sketch\n")
        f.write("Count-Min Sketch는 스트림에서 항목별 등장 빈도를 근사적으로 추정하는 알고리즘이다. ")
        f.write("여러 해시 함수를 이용해 2차원 배열에 빈도를 저장하고, 조회 시 각 행의 값 중 최솟값을 사용한다.\n\n")

        f.write("## 3. 구현 방식\n")
        f.write("데이터는 파일 전체를 한 번에 메모리에 올리지 않고, ratings.dat 파일을 한 줄씩 읽는 generator 방식으로 처리하였다. ")
        f.write("Bloom Filter는 사용자-영화 쌍을 key로 사용하여 포함 여부를 확인하였고, Count-Min Sketch는 movie_id를 key로 사용하여 영화별 평가 횟수를 추정하였다.\n\n")

        f.write("## 4. 실험 환경\n")
        f.write("- 언어: Python 3\n")
        f.write("- 주요 라이브러리: 표준 라이브러리, matplotlib\n")
        f.write("- 데이터 처리 방식: 파일을 한 줄씩 읽는 스트리밍 방식\n")
        f.write("- 성능 측정: time.perf_counter(), tracemalloc, 자체 memory_mb 함수 사용\n\n")

        f.write("## 5. 파라미터 설정\n")
        f.write("### Bloom Filter\n")
        f.write("| bit size | hash count |\n|---:|---:|\n")
        for r in bloom_rows:
            f.write(f"| {r['bit_size']:,} | {r['hash_count']} |\n")
        f.write("\n### Count-Min Sketch\n")
        f.write("| width | depth |\n|---:|---:|\n")
        for r in cms_rows:
            f.write(f"| {r['width']:,} | {r['depth']} |\n")
        f.write("\n")

        f.write("## 6. 정확도 비교 결과\n")
        f.write("### Bloom Filter\n")
        f.write("| bit size | hash count | False Positive Rate | False Negative |\n|---:|---:|---:|---:|\n")
        for r in bloom_rows:
            f.write(f"| {r['bit_size']:,} | {r['hash_count']} | {f6(r['false_positive_rate'])} | {r['false_negative']} |\n")
        f.write("\n")
        f.write("### Count-Min Sketch\n")
        f.write("| width | depth | MAE | Avg Relative Error | Max Error |\n|---:|---:|---:|---:|---:|\n")
        for r in cms_rows:
            f.write(f"| {r['width']:,} | {r['depth']} | {r['mae']:.4f} | {f6(r['avg_relative_error'])} | {r['max_error']} |\n")
        f.write("\n")

        f.write("## 7. 메모리 사용량 비교 결과\n")
        f.write("| 알고리즘 | 파라미터 | 메모리(MB) |\n|---|---|---:|\n")
        for r in bloom_rows:
            f.write(f"| Bloom Filter | bit={r['bit_size']:,}, hash={r['hash_count']} | {r['algorithm_memory_mb']:.4f} |\n")
        for r in cms_rows:
            f.write(f"| Count-Min Sketch | width={r['width']:,}, depth={r['depth']} | {r['algorithm_memory_mb']:.4f} |\n")
        f.write("\n")

        f.write("## 8. 처리 시간 비교 결과\n")
        f.write("| 알고리즘 | 파라미터 | build time(sec) | query time(sec) |\n|---|---|---:|---:|\n")
        for r in bloom_rows:
            f.write(f"| Bloom Filter | bit={r['bit_size']:,}, hash={r['hash_count']} | {r['build_time_sec']:.4f} | {r['query_time_sec']:.4f} |\n")
        for r in cms_rows:
            f.write(f"| Count-Min Sketch | width={r['width']:,}, depth={r['depth']} | {r['build_time_sec']:.4f} | {r['query_time_sec']:.4f} |\n")
        f.write("\n")

        f.write("## 9. 알고리즘별 장단점 분석\n")
        f.write("Bloom Filter는 적은 메모리로 원소 포함 여부를 빠르게 확인할 수 있다는 장점이 있었다. ")
        f.write("하지만 bit size가 작거나 hash 함수 수가 적절하지 않으면 False Positive Rate가 증가하였다. ")
        f.write("따라서 정확도를 높이려면 더 큰 비트 배열이 필요하고, 이 경우 메모리 사용량도 증가한다.\n\n")
        f.write("Count-Min Sketch는 전체 빈도 dictionary를 저장하지 않고도 영화별 평가 횟수를 근사할 수 있었다. ")
        f.write("width와 depth가 증가하면 충돌이 줄어들어 오차가 감소했지만, 배열 크기가 커지기 때문에 메모리 사용량도 함께 증가하였다.\n\n")

        f.write("## 10. 결론\n")
        f.write(f"Bloom Filter 실험에서는 bit size={best_bloom['bit_size']:,}, hash count={best_bloom['hash_count']} 설정이 가장 낮은 False Positive Rate를 보였다. ")
        f.write(f"Count-Min Sketch 실험에서는 width={best_cms['width']:,}, depth={best_cms['depth']} 설정이 가장 낮은 MAE를 보였다. ")
        f.write("전체적으로 파라미터를 크게 설정할수록 정확도는 좋아졌지만 메모리 사용량이 증가하는 trade-off가 확인되었다. ")
        f.write("실제 서비스 로그 분석에서 단순 포함 여부 확인이 필요하면 Bloom Filter가 적합하고, 항목별 빈도 추정이 필요하면 Count-Min Sketch가 더 적합하다고 판단된다.\n")

    print("[SAVE]", path)


def save_summary(gt, bloom_rows, cms_rows):
    path = os.path.join(RESULT_DIR, "summary.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("OSS 스트리밍 알고리즘 실험 요약\n")
        f.write("================================\n")
        f.write(f"전체 레코드 수: {gt['total']:,}\n")
        f.write(f"고유 사용자 수: {len(gt['users']):,}\n")
        f.write(f"고유 영화 수: {len(gt['movies']):,}\n")
        f.write(f"고유 사용자-영화 쌍 수: {len(gt['pair_set']):,}\n\n")

        f.write("[Bloom Filter]\n")
        for r in bloom_rows:
            f.write(
                f"bit={r['bit_size']:,}, hash={r['hash_count']}, "
                f"FPR={r['false_positive_rate']:.6f}, "
                f"memory={r['algorithm_memory_mb']:.4f}MB, "
                f"time={r['build_time_sec']:.4f}s\n"
            )

        f.write("\n[Count-Min Sketch]\n")
        for r in cms_rows:
            f.write(
                f"width={r['width']:,}, depth={r['depth']}, "
                f"MAE={r['mae']:.4f}, "
                f"avg_rel_error={r['avg_relative_error']:.6f}, "
                f"memory={r['algorithm_memory_mb']:.4f}MB, "
                f"time={r['build_time_sec']:.4f}s\n"
            )
    print("[SAVE]", path)


def main():
    prepare_dirs()
    download_dataset()

    gt = make_ground_truth()
    bloom_rows = run_bloom_filter_experiments(gt)
    cms_rows = run_cms_experiments(gt)

    save_csv("bloom_results.csv", bloom_rows)
    save_csv("cms_results.csv", cms_rows)
    save_summary(gt, bloom_rows, cms_rows)
    try_make_plots(bloom_rows, cms_rows)
    make_markdown_report(gt, bloom_rows, cms_rows)

    print("\n[DONE] 실험 완료")
    print("results 폴더에 csv, 그래프, 보고서 초안이 저장되었습니다.")


if __name__ == "__main__":
    main()
