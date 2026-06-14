# 스트리밍 알고리즘 2종 구현 및 정확도-메모리 트레이드오프 분석

## 1. 데이터셋 설명
본 과제에서는 MovieLens 1M 데이터셋의 ratings.dat 파일을 사용하였다. 해당 데이터는 사용자 ID, 영화 ID, 평점, 시간 정보로 구성되어 있으며 사용자-영화 평점 로그를 스트리밍 데이터처럼 한 줄씩 읽어 처리하였다.

- 전체 레코드 수: 1,000,209
- 고유 사용자 수: 6,040
- 고유 영화 수: 3,706
- 고유 사용자-영화 쌍 수: 1,000,209

## 2. 선택한 알고리즘 개요
### 2.1 Bloom Filter
Bloom Filter는 여러 개의 해시 함수를 이용해 원소의 포함 여부를 근사적으로 판단하는 자료구조이다. 메모리를 적게 사용하지만, 실제로 존재하지 않는 원소를 존재한다고 판단하는 False Positive가 발생할 수 있다.

### 2.2 Count-Min Sketch
Count-Min Sketch는 스트림에서 항목별 등장 빈도를 근사적으로 추정하는 알고리즘이다. 여러 해시 함수를 이용해 2차원 배열에 빈도를 저장하고, 조회 시 각 행의 값 중 최솟값을 사용한다.

## 3. 구현 방식
데이터는 파일 전체를 한 번에 메모리에 올리지 않고, ratings.dat 파일을 한 줄씩 읽는 generator 방식으로 처리하였다. Bloom Filter는 사용자-영화 쌍을 key로 사용하여 포함 여부를 확인하였고, Count-Min Sketch는 movie_id를 key로 사용하여 영화별 평가 횟수를 추정하였다.

## 4. 실험 환경
- 언어: Python 3
- 주요 라이브러리: 표준 라이브러리, matplotlib
- 데이터 처리 방식: 파일을 한 줄씩 읽는 스트리밍 방식
- 성능 측정: time.perf_counter(), tracemalloc, 자체 memory_mb 함수 사용

## 5. 파라미터 설정
### Bloom Filter
| bit size | hash count |
|---:|---:|
| 5,000,000 | 3 |
| 10,000,000 | 5 |
| 20,000,000 | 7 |

### Count-Min Sketch
| width | depth |
|---:|---:|
| 1,000 | 3 |
| 5,000 | 5 |
| 10,000 | 7 |

## 6. 정확도 비교 결과
### Bloom Filter
| bit size | hash count | False Positive Rate | False Negative |
|---:|---:|---:|---:|
| 5,000,000 | 3 | 0.087900 | 0 |
| 10,000,000 | 5 | 0.008650 | 0 |
| 20,000,000 | 7 | 0.000250 | 0 |

### Count-Min Sketch
| width | depth | MAE | Avg Relative Error | Max Error |
|---:|---:|---:|---:|---:|
| 1,000 | 3 | 351.4838 | 23.996312 | 2756 |
| 5,000 | 5 | 1.7145 | 0.048651 | 733 |
| 10,000 | 7 | 0.0084 | 0.000036 | 31 |

## 7. 메모리 사용량 비교 결과
| 알고리즘 | 파라미터 | 메모리(MB) |
|---|---|---:|
| Bloom Filter | bit=5,000,000, hash=3 | 0.5960 |
| Bloom Filter | bit=10,000,000, hash=5 | 1.1921 |
| Bloom Filter | bit=20,000,000, hash=7 | 2.3842 |
| Count-Min Sketch | width=1,000, depth=3 | 0.0114 |
| Count-Min Sketch | width=5,000, depth=5 | 0.0954 |
| Count-Min Sketch | width=10,000, depth=7 | 0.2670 |

## 8. 처리 시간 비교 결과
| 알고리즘 | 파라미터 | build time(sec) | query time(sec) |
|---|---|---:|---:|
| Bloom Filter | bit=5,000,000, hash=3 | 12.1421 | 0.2417 |
| Bloom Filter | bit=10,000,000, hash=5 | 14.7942 | 0.2752 |
| Bloom Filter | bit=20,000,000, hash=7 | 17.4918 | 0.2786 |
| Count-Min Sketch | width=1,000, depth=3 | 11.3605 | 0.0078 |
| Count-Min Sketch | width=5,000, depth=5 | 14.0216 | 0.0089 |
| Count-Min Sketch | width=10,000, depth=7 | 16.7549 | 0.0099 |

## 9. 알고리즘별 장단점 분석
Bloom Filter는 적은 메모리로 원소 포함 여부를 빠르게 확인할 수 있다는 장점이 있었다. 하지만 bit size가 작거나 hash 함수 수가 적절하지 않으면 False Positive Rate가 증가하였다. 따라서 정확도를 높이려면 더 큰 비트 배열이 필요하고, 이 경우 메모리 사용량도 증가한다.

Count-Min Sketch는 전체 빈도 dictionary를 저장하지 않고도 영화별 평가 횟수를 근사할 수 있었다. width와 depth가 증가하면 충돌이 줄어들어 오차가 감소했지만, 배열 크기가 커지기 때문에 메모리 사용량도 함께 증가하였다.

## 10. 결론
Bloom Filter 실험에서는 bit size=20,000,000, hash count=7 설정이 가장 낮은 False Positive Rate를 보였다. Count-Min Sketch 실험에서는 width=10,000, depth=7 설정이 가장 낮은 MAE를 보였다. 전체적으로 파라미터를 크게 설정할수록 정확도는 좋아졌지만 메모리 사용량이 증가하는 trade-off가 확인되었다. 실제 서비스 로그 분석에서 단순 포함 여부 확인이 필요하면 Bloom Filter가 적합하고, 항목별 빈도 추정이 필요하면 Count-Min Sketch가 더 적합하다고 판단된다.
