"""Authored fictional examples for CPU pipeline tests and local review flags."""

from ml.review_training_data import LEAVES, ReviewExample, Span

# These phrases were written for the fixture. Every row has explicit, bounded supervision.
CASES = (
    ("조별 프로젝트를 했고 역할이 간단해서 부담이 적었다.", "workload.teamwork", "POSITIVE",
     {"teamwork_presence": "PRESENT", "teamwork_burden": "LOW"}),
    ("조모임도 팀 프로젝트도 없었다.", "workload.teamwork", "NEUTRAL", {"teamwork_presence": "ABSENT"}),
    ("팀 발표 준비에 시간이 많이 들고 역할 부담이 컸다.", "workload.teamwork", "NEGATIVE",
     {"teamwork_presence": "PRESENT", "teamwork_burden": "HIGH"}),
    ("조별 실습은 온라인 분반에서만 실시한다.", "workload.teamwork", "NEUTRAL",
     {"teamwork_presence": "CONDITIONAL"}),
    ("과제는 매주 나왔지만 10분이면 끝나고 문제도 쉬웠다.", "workload.assignment", "MIXED",
     {"assignment_presence": "PRESENT", "assignment_volume": "HIGH", "assignment_difficulty": "EASY",
      "assignment_burden": "LOW"}),
    ("정규 과제는 한 번도 없었어요.", "workload.assignment", "NEUTRAL", {"assignment_presence": "ABSENT"}),
    ("과제는 2회뿐이지만 풀이가 어려워 주말 내내 했다.", "workload.assignment", "NEGATIVE",
     {"assignment_presence": "PRESENT", "assignment_volume": "LOW", "assignment_difficulty": "HARD",
      "assignment_burden": "HIGH"}),
    ("특별 분반이면 추가 과제가 나온다.", "workload.assignment", "NEUTRAL",
     {"assignment_presence": "CONDITIONAL"}),
    ("성적을 후하게 주는 편이다.", "grade.generosity", "POSITIVE", {"grade_generosity": "GENEROUS"}),
    ("학점 기준이 까다롭고 성적을 박하게 준다.", "grade.generosity", "NEGATIVE", {"grade_generosity": "STRICT"}),
    ("학점은 후하지도 박하지도 않은 보통이었다.", "grade.generosity", "NEUTRAL", {"grade_generosity": "NORMAL"}),
    ("내 성적은 A+, 이전 학기에는 A-였어요.", "grade.own_grade", "NEUTRAL", {}),
    ("서술형 시험을 2회 봤다.", "exam.type", "NEUTRAL", {"exam_type": "WRITTEN"}),
    ("객관식 시험을 1회 봤다.", "exam.type", "NEUTRAL", {"exam_type": "MULTIPLE_CHOICE"}),
    ("중간 시험 문제가 어려웠다.", "exam.difficulty", "NEGATIVE", {"exam_difficulty": "HARD"}),
    ("기말 시험 문제는 쉬웠다.", "exam.difficulty", "POSITIVE", {"exam_difficulty": "EASY"}),
    ("설명 순서가 명료해 개념을 이해하기 쉬웠다.", "teaching.explanation", "POSITIVE", {}),
    ("내용에서 이론과 실무를 연결해 유용했다.", "content.practicality", "POSITIVE", {}),
    ("강의실 스피커가 작아서 뒷자리에서 듣기 힘들었다.", "other.classroom", "NEGATIVE", {}),
    ("예제는 2–4개였고 평가 비중은 12.5%였다.", "grade.criteria", "NEUTRAL", {}),
)
FLAGS = {topic: tuple(item[0] for item in CASES if item[1] == topic) for _, topic, _, _ in CASES}


def fixture(reviews=90):
    results = []
    for i in range(reviews):
        offset = 0
        for j in range(4):
            phrase, topic, direction, attributes = CASES[(i * 7 + j * 3) % len(CASES)]
            topics, directions = {topic}, {topic: direction}
            attributes = attributes.copy()
            if j == 3 and topic != "content.understanding":
                phrase = phrase.rstrip(".") + ", 다만 기본 개념은 이해하기 쉬웠다."
                topics.add("content.understanding")
                directions["content.understanding"] = "POSITIVE"
            text = f"{phrase} 가상 사례 {i + 1}-{j + 1}."
            evidence = Span(start=offset, end=offset + len(phrase))
            results.append(ReviewExample(
                dataset_version="synthetic-rem08-v1", review_id=f"syn-{i}", sentence_id=f"syn-{i}-{j}",
                course=f"ECO{1000 + i % 6}", term=f"202{2 + i % 4}-{1 + (i // 4) % 2}",
                text=text, origin=Span(start=offset, end=offset + len(text)),
                topics=topics, negative_topics=set(LEAVES) - topics, directions=directions, attributes=attributes,
                evidence={key: [evidence] for key in topics}, annotation_ref="authored-fixture-v1",
                review_state="synthetic_gold",
            ))
            offset += len(text) + 1
    return results


def boundary_fixture():
    # Separate synthetic sentences for negation, mixed topics, and unmentioned claims.
    samples = (
        ("협업 산출물은 없지만 개인 보고서를 냈다.", {"teamwork_presence": "ABSENT", "assignment_presence": "PRESENT"}),
        ("힘든 조별 활동은 아니었고 네 명씩 결과물을 발표했다.", {"teamwork_presence": "PRESENT", "teamwork_burden": "LOW"}),
        ("조 활동이 있는지는 학기마다 다를 것 같다.", {}),
        ("이번에는 홀수 분반에서만 공동 발표를 진행했다.", {"teamwork_presence": "CONDITIONAL"}),
        ("내가 받은 점수는 높았다. 다른 학생 점수는 모른다.", {}),
        ("성적을 넉넉히 준다는 소문과 달리 기준이 몹시 박했다.", {"grade_generosity": "STRICT"}),
        ("열심히 한 만큼 챙겨 준다는 느낌이었고 채점이 후했다.", {"grade_generosity": "GENEROUS"}),
        ("점수는 특별히 잘 주지도 못 주지도 않았다.", {"grade_generosity": "NORMAL"}),
        ("이번 분반은 개별 제출물 없이 수업만 듣고 끝났다.", {"assignment_presence": "ABSENT"}),
        ("작업 자체가 짧은 건 아니지만 별도 과제는 없었다.", {"assignment_presence": "ABSENT"}),
        ("추가 점수를 고른 사람만 연습지를 낸다.", {"assignment_presence": "CONDITIONAL"}),
        ("매시간 문제를 풀어 제출했으나 막히는 부분은 거의 없었다.",
         {"assignment_presence": "PRESENT", "assignment_difficulty": "EASY"}),
        ("자료 해석 보고서 한 건을 마치기까지 일주일 내내 고생했다.",
         {"assignment_presence": "PRESENT", "assignment_burden": "HIGH"}),
        ("두 명씩 짝을 지어 발표했고 매주 별도 개별 보고서도 제출했다.",
         {"teamwork_presence": "PRESENT", "assignment_presence": "PRESENT"}),
        ("시험만 보고 끝나서 따로 제출할 게 없고 조 활동도 하지 않았다.",
         {"teamwork_presence": "ABSENT", "assignment_presence": "ABSENT"}),
        ("원래 조별 발표였으나 이번 온라인 분반에는 팀 활동이 전혀 없었다.", {"teamwork_presence": "ABSENT"}),
        ("부하가 낮다고 했더니 상대가 진심인지 되물었다.", {}),
        ("마지막 문제는 손으로 과정을 서술해야 했다.", {"exam_type": "WRITTEN"}),
        ("네 개 보기 중 답을 고르는 식으로만 냈다.", {"exam_type": "MULTIPLE_CHOICE"}),
        ("어렵다는 말을 듣긴 했는데 실제 문제는 수월했다.", {"exam_difficulty": "EASY"}),
        ("나는 B였지만 여러 사람에게 후하게 점수를 주셨다.", {"grade_generosity": "GENEROUS"}),
        ("과제가 간단하지 않았지만 조 단위로 했던 건 아니었다.",
         {"assignment_presence": "PRESENT", "assignment_difficulty": "HARD", "teamwork_presence": "ABSENT"}),
        ("학점 기준을 미리 공지했으나 점수 관대함은 알 수 없다.", {}),
        ("과제 부담이 없다는 뜻으로 과제가 없었다고 생각하면 곤란하다.", {"assignment_presence": "PRESENT"}),
    )
    from ml.review_training_data import ATTRIBUTES

    result = []
    for i, (text, attributes) in enumerate(samples):
        span = Span(start=0, end=len(text))
        topics = {ATTRIBUTES[head][0] for head in attributes}
        result.append(ReviewExample(
            dataset_version="synthetic-rem08-final-boundary-v1", review_id=f"syn-boundary-{i}",
            sentence_id=f"syn-boundary-{i}-0", course=f"ECO{2000 + i}", term="2025-2",
            text=text, origin=span, topics=topics, attributes=attributes,
            evidence={head: [span] for head in topics}, annotation_ref="authored-holdout-v1",
            review_state="synthetic_gold",
        ))
    return result
