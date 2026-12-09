/** 어디서든 '자료 넣기' 창을 연다(채팅 칩, 가벼운 보보의 안내 버튼).
 *
 *  App 은 이 이벤트를 듣고 지식베이스 탭으로 넘어간다. 탭은 늦게 불러오므로(lazy) 이벤트가
 *  떠날 때 아직 없을 수 있다 — 그래서 sessionStorage 에 표시를 남기고, 탭이 뜨면서 그것을 본다. */
export const KB_ADD_EVENT = 'mt:kb-add';
export const KB_ADD_FLAG = 'mt-kb-add';

export function openKbAdd(): void {
  sessionStorage.setItem(KB_ADD_FLAG, '1');
  window.dispatchEvent(new CustomEvent(KB_ADD_EVENT));
}
