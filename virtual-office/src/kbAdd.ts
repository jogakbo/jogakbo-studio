/** 어디서든 '자료 넣기' 창을 연다(채팅 칩, 기본 보보의 안내 버튼).
 *
 *  App 은 이 이벤트를 듣고 지식베이스 탭으로 넘어간다. 탭은 늦게 불러오므로(lazy) 이벤트가
 *  떠날 때 아직 없을 수 있다 — 그래서 sessionStorage 에 표시를 남기고, 탭이 뜨면서 그것을 본다. */
export const KB_ADD_EVENT = 'mt:kb-add';
export const KB_ADD_FLAG = 'mt-kb-add';

export function openKbAdd(): void {
  sessionStorage.setItem(KB_ADD_FLAG, '1');
  window.dispatchEvent(new CustomEvent(KB_ADD_EVENT));
}

/** 어디서든 위키 문서 하나를 연다(채팅의 링크 결과 카드, 12-11). 지식베이스 탭으로 넘어가 그 문서를 연다.
 *  탭이 늦게 뜰 수 있어 경로를 sessionStorage 에 남긴다. */
export const KB_OPEN_EVENT = 'mt:kb-open';
export const KB_OPEN_PATH = 'mt-kb-open-path';

export function openKbDoc(path: string): void {
  sessionStorage.setItem(KB_OPEN_PATH, path);
  window.dispatchEvent(new CustomEvent(KB_OPEN_EVENT));
}
