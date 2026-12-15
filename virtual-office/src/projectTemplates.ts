/** 처음 맡겨 보기 좋은 프로젝트 템플릿(12-10, S6).
 *
 *  모양이 정해져 있고 한 번에 끝나는 일로 골랐다. 누르면 채팅이 맡기기 모드로 열리고 지시 칸이
 *  채워진다 — 보내기는 사용자가 한다(고쳐 쓰고 보낼 수 있게).
 *
 *  실측(12-10, 빈 시험 복사본, qwen2.5:7b 하나, 착수 승인부터 결재함까지):
 *  - 처음(규칙 그대로): 회의 안건 605초 멈춤(1/5), 위키 요약 489초 멈춤(2개 중 1개).
 *  - 작은 로컬 모델이면 산출물 하나로 + 「자료 불필요」 종류를 넣은 뒤:
 *    회의 안건 30초 · 비교표 36초 · 간단한 코드 24초 — 셋 다 결재함까지.
 *    위키 요약(연구 규칙 그대로) 151초 멈춤 — 7b 검토가 근거에 있는 문장도 지어냈다고 반려.
 *  그래서 끝까지 가는 셋을 앞에 두고, 위키 요약은 큰 모델용으로 맨 뒤에 둔다. */
/** kind 'nodata' = 「자료 불필요」: 위키를 조회하지 않고, 연구용 근거 규칙("자료가 없다고 첫머리에",
 *  "근거에 없는 시간·수치는 반려")을 빼고 돈다(서버 projects.KINDS, project_runner NODATA 주석).
 *  위키를 근거로 쓰는 템플릿에는 붙이지 않는다. */
export interface ProjectTemplate { id: string; label: string; hint: string; text: string; kind?: 'nodata' }

export const PROJECT_TEMPLATES: ProjectTemplate[] = [
  { id: 'agenda', label: '회의 안건 초안', hint: '모양이 정해진 짧은 글',
    text: '다음 주 팀 회의 안건 초안을 써 줘. 안건은 다섯 개, 안건마다 목적 한 줄과 예상 시간(분)을 적고, 맨 아래에 합계 시간을 적어 줘.', kind: 'nodata' },
  { id: 'compare', label: '비교표 만들기', hint: '표 하나와 세 줄 결론',
    text: '노트북 저장장치로 SSD 와 HDD 를 비교하는 표를 만들어 줘. 비교 항목은 속도, 값, 수명, 소음, 알맞은 쓰임 다섯 가지. 표 아래에 세 줄 결론.', kind: 'nodata' },
  { id: 'code', label: '간단한 코드', hint: '파이썬 함수 하나',
    text: 'csv 파일에서 지정한 열의 평균을 구하는 파이썬 함수를 써 줘. 표준 라이브러리만 쓰고, 빈 칸과 숫자가 아닌 값은 건너뛰고, 예시 입력과 출력을 함께 적어 줘.', kind: 'nodata' },
  { id: 'wiki-summary', label: '위키 문서 요약', hint: '내 위키를 근거로 · 큰 모델에 알맞음',
    text: '위키의 「조각보 둘러보기」 문서를 처음 쓰는 사람을 위한 한 쪽 안내문으로 정리해 줘. 소제목 셋, 소제목마다 두세 줄. 위키에 없는 내용은 넣지 마.' },
];

export const DELEGATE_EVENT = 'mt:delegate';

/** dept = 부서 카드의 「이 부서에 맡기기」(12-10, 입구 하나). 산출물이 모두 그 부서로 간다. */
export interface DelegateDetail { text: string; kind?: 'nodata'; dept?: string }

/** 채팅을 맡기기 모드로 열고 지시 칸을 채운다(App 이 듣는다). 일을 맡기는 **유일한 창**이다 —
 *  머리 「＋ 새 프로젝트」, 템플릿, 부서 카드가 모두 이것을 부른다. */
export function openDelegate(t: Partial<DelegateDetail> = {}): void {
  window.dispatchEvent(new CustomEvent<DelegateDetail>(DELEGATE_EVENT,
    { detail: { text: t.text ?? '', kind: t.kind, dept: t.dept } }));
}
