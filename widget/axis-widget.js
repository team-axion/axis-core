/*
 * AXIS 안내 위젯 v0 (axis-widget/0.2) — 의존성 없음, 빌드 없음, 파일 하나.
 *
 * 넣는 법
 *   운영자: <script src="http://127.0.0.1:8765/widget.js" data-site="mini-admin" [data-lang="en"] async></script>  (메인 월드)
 *   확장:   content script가 globalThis.AXIS_WIDGET_CONFIG = {server, site, client:'extension', transport, store, lang}를 먼저 둠
 *           (격리 월드. observer.js도 content script로 먼저 들어옴)
 *   테스트: data-axis-test(운영자) / config.test(확장)일 때만 shadow root를 open으로, __axisWidget.state()를 노출.
 * 일반 <script>와 content script 둘 다에서 돌아야 해서 ES module 문법(import/export)은 안 쓴다.
 *
 * 하는 일: 도움(FAB) → 요청 입력 → 서버 /session(후보 + 경로) → 미리보기(되돌릴 수 없는 단계 경고) → 안내 시작 →
 *   단계마다 관측기 resolve로 실제 요소를 찾아 테두리 표시. 사용자가 누르면(클릭/입력/URL/DOM 변화) 관측기 스냅샷 →
 *   /session/check(서버가 where + 다음 단계 판정 + 재경로) → 다음 단계 / 신호등 메시지.
 *   위젯은 페이지 요소를 절대 대신 누르지 않는다(click()/dispatchEvent/submit 호출 없음).
 * 보안(docs/security.md): 경로/단계/확인 상태는 서버 세션에 있고, 저장소에는 불투명한 토큰 하나만 둔다
 *   (운영자 sessionStorage, 확장 chrome.storage.session). 되돌릴 수 없는 단계의 locator는 서버가 확인 전에는 안 준다.
 *   확인은 확인 창 버튼의 진짜 사용자 클릭(isTrusted)에서만 1회용 nonce와 함께 서버에 기록한다.
 *   위젯이 반응하는 사용자 이벤트는 전부 isTrusted만 받는다.
 */
(function () {
  'use strict';
  var G = globalThis;
  // 같은 월드에서 두 번, 또는 운영자 <script> + 확장(다른 월드)이 둘 다 넣으면 먼저 붙은 하나만 쓴다
  if (G.__axisWidget || document.querySelector('axis-help')) return;
  var VERSION = 'axis-widget/0.2';

  // ───────────── 설정 ─────────────
  function readConfig() {
    // 평범한 객체 + 문자열 server만 믿는다. <a id="AXIS_WIDGET_CONFIG" name="server" href=…> 두 개로 전역을 HTMLCollection으로
    // 덮으면(DOM clobbering, JS 없이 HTML만으로) server가 공격자 주소가 되고 observer.js를 거기서 불러 스크립트가 돌았다(리뷰 1)
    var c = G.AXIS_WIDGET_CONFIG;
    var plain = c && typeof c === 'object' &&
        (Object.getPrototypeOf(c) === Object.prototype || Object.getPrototypeOf(c) === null);
    // 확장 content script(cs.js)가 이 페이지는 설정에 없다고 표시함: 페이지 DOM의 <script data-site>를 설정으로 읽지 않는다(리뷰 2 B2)
    if (plain && c.off === true) return null;
    if (plain && typeof c.server === 'string') return c;
    // document.currentScript는 <img name="currentScript" src=공격자 data-site=…> 같은 HTML만으로 덮인다(Document 이름 접근이
    // 내장 속성을 가림, 리뷰 2 B1). 원래 getter를 Document.prototype에서 꺼내 부르고 진짜 <script>인지 본다.
    // 'script[src*=widget.js]'를 DOM에서 찾던 대체 경로는 주입된 태그를 고를 수 있어서 뺐다(일반 <script>/async에서는 currentScript가 있음)
    var s = null;
    try {
      var d = Object.getOwnPropertyDescriptor(Document.prototype, 'currentScript');
      s = d && d.get ? d.get.call(document) : null;
    } catch (e) { s = null; }
    if (!(s instanceof HTMLScriptElement) || !s.getAttribute('data-site')) return null;
    return { server: new URL(s.src, location.href).origin, site: s.getAttribute('data-site'), client: 'widget',
      lang: s.getAttribute('data-lang'), test: s.hasAttribute('data-axis-test') };
  }
  var cfg = readConfig();
  if (!cfg) return;
  var TEST = cfg.test === true;

  // ───────────── 말 (data-lang="ko"|"en", 기본 ko). 단계 문구는 서버가 lang에 맞춰 줌, 후보/힌트는 지도 라벨 그대로 ─────────────
  // 문구 규칙(docs/ui-redesign.md §6): 해요체, 짧게, 상태와 다음 행동만. 느낌표·'주세요'·'드려요'·'할게요'·이모지 없음.
  // 테스트/하네스가 비교하는 문구는 docs/ui-audit.md §4. '찾는 중…'(eval 하네스)과 '마우스를 올려'(executor HOVER_TEXT)는 그대로 둔다.
  var STR = {
    ko: {
      fabAria: 'AXIS 열기', title: 'AXIS', close: '닫기', closeAria: '길 안내 닫기',
      askLabel: '찾는 일을 입력하세요', askPh: '주문 취소하기', voice: '음성', voiceSoon: '브라우저의 음성 인식으로 입력해요(Chrome은 음성을 인식 서비스에 보내요)',
      voiceAria: '음성으로 입력', voiceOn: '듣는 중이에요. 누르면 멈춰요', voiceErrDenied: '마이크 권한이 필요해요. 주소창의 사이트 설정에서 마이크를 허용하세요',
      voiceErrNone: '말씀이 들리지 않았어요. 다시 눌러 말해 보세요', voiceErrMic: '마이크를 찾지 못했어요', voiceErrNet: '음성 인식에 연결하지 못했어요. 글로 입력하세요', voiceErr: '음성 입력이 안 됐어요. 글로 입력하세요', howAria: '안내 방식 보기', find: '찾기', candsH: '찾은 일', previewH: '가는 길', start: '안내 시작',
      barAria: '단계 안내', stop: '그만하기', dlgTitle: '누르면 되돌릴 수 없어요', dlgTitleUnk: '누른 뒤 되돌리지 못할 수도 있어요',
      ack: '되돌릴 수 없다는 것을 확인했어요', ackUnk: '되돌리지 못할 수도 있다는 것을 확인했어요', show: '버튼 위치 보기', cancel: '그만두기',
      dlgSmall: '버튼은 직접 눌러요. 안내는 대신 누르지 않아요.', dlgNext: '다음 단계', dlgPicked: '고른 항목: {0}', dlgItem: '대상 항목: {0}',
      timeout: '응답 시간 초과', noServer: '서버에 연결하지 못했어요. ({0})', expired: '안내 세션이 끝났어요. 다시 찾으면 처음부터 안내해요.',
      lostNone: '없는 화면이에요. 다시 찾아볼까요?',
      lostDiff: '예상한 화면과 많이 달라요. 다시 찾아볼까요?',
      noRoute: '여기서 목표로 갈 수 없어요',
      loop: '같은 곳을 맴돌고 있어요. 사이트가 바뀌었을 수 있어요. 다시 찾아볼까요?',
      replanned: '가는 길을 다시 찾았어요.',
      restarted: '가는 길을 다시 찾았어요.',
      restartNoRoute: '이 화면에서는 길을 찾을 수 없어요. 시작 화면으로 되돌아가볼까요?',
      back: '이전 화면이에요.', onTrack: '',
      looksDiff: '화면이 지도와 조금 달라 보여요. 테두리가 맞는지 보고 누르세요.',
      miss: '이 화면에서 안내할 요소를 찾지 못했어요. 화면을 확인한 뒤 "다시 확인"을 누르세요.',
      similar: '지도와 이름이 조금 다른 요소를 표시했어요. 맞는지 보고 누르세요.',
      doneAction: '결과는 사이트 화면에서 확인하세요.', doneState: '도착했어요.',
      confirmAgain: '확인 시간이 지났어요. 확인 창에서 다시 확인하세요.',
      polluted: '이 페이지가 브라우저 기본 기능을 바꿔 놓아서 안내가 틀릴 수 있어요.',
      neutralized: '이 페이지가 브라우저 기본 기능 일부를 바꿨지만, 안내에 영향이 없게 우회했어요.',
      searching: '찾는 중…', notFound: '검색 결과가 없어요. 다른 검색어로 다시 시도해보세요.',
      optMissing: '이 사이트에서 {0}에 \'{1}\'은(는) 고를 수 없어요. {2}{3}은(는) 고를 수 있어요.', optSeen: '', routing: '경로를 찾는 중…',
      chooseNoRoute: '여기서는 그 일로 가는 길이 지도에 없어요.', nSteps: '{0}단계', unreachable: '여기서 갈 수 없음',
      irrev: '되돌릴 수 없음', needConfirm: '확인 필요', unknownResult: '결과 모름', already: '이미 그 화면에 있어요.',
      lastWarn: '마지막 단계는 확인을 받은 뒤에 버튼 위치를 보여 줘요.', screenOf: '{0} 화면',
      done: '안내 끝', lost: '길을 잃었어요', stepOf: '단계 {0} / {1}', closeBar: '닫기',
      moreCands: '다른 후보 {0}개', lessCands: '후보 접기', goal: '목표', next: '다음',
      toHome: '처음으로', howH: '도움말', how1: '웹사이트에서 길을 찾아 한 단계씩 표시해요', how2: '안내에 따라 버튼을 눌러요',
      how3: '되돌릴 수 없는 단계는 먼저 확인을 받아요', recentH: '최근에 찾은 일', min: '접기', minAria: '안내 카드 접기',
      resumeAria: '안내 카드 펼치기, 단계 {0} / {1}', nextLast: '마지막 단계예요', goto: '테두리로 이동', gotoAria: '테두리 친 요소로 키보드 포커스 옮기기',
      restart: '여기서 다시 찾기', home: '시작 화면으로 가기', retry: '다시 확인', filled: '입력을 마쳤어요',
      imLost: '길을 모르겠어요', imLostAria: '길을 모르겠어요: 지금 화면에서 가는 길을 다시 찾기',
      pickQ: '어느 항목인가요? 고르면 그 줄에 테두리가 생겨요.', pickFilterAria: '항목 이름으로 찾기',
      pickFilterPh: '이름으로 찾기', pickNone: '맞는 항목이 없어요.',
      // (design-v2 2단계) live 항목 묶기·대상 확인
      pickTie: '요청과 비슷한 항목이 여럿이에요. 원하는 항목을 고르세요(비슷한 것이 위에 있어요).',
      pickNoInst: '요청에 어느 항목인지가 없어요. 원하는 항목을 고르세요.',
      pickCross: '\'{0}\'과(와) 일치하는 항목을 확인하지 못했어요. 원하는 항목을 고르세요.',
      absent: '\'{0}\'이(가) 이 목록에 안 보여요. 다른 쪽이나 검색으로 찾아보거나, 목록에서 직접 고르세요.',
      absentPick: '목록에서 직접 고르기', absentTitle: '목록에 없어요',
      mismatch: '요청한 \'{0}\'과(와) 지금 누를 대상 \'{1}\'이(가) 달라 보여요. 안내를 멈췄어요.',
      mismatchTitle: '대상이 달라요', mismatchUse: '이 항목이 맞아요', mismatchAgain: '여기서 다시 찾기',
      walkNext: '\'{0}\'이(가) 이 쪽에 없어서 다음 쪽에서 찾아요. 표시한 링크를 누르세요.',
      walkList: '\'{0}\'이(가) 이 목록에 없어서 다른 목록에서 찾아요.',
      boundText: '목록에서 \'{0}\'을(를) 누르세요', dlgTarget: '누를 대상: {0}', dlgHowUser: ' (직접 고른 항목)', dlgHowLex: ' (요청한 \'{0}\'과(와) 맞음)',
      dlgHowLlm: ' (요청과 뜻이 맞는 항목으로 골랐어요. 맞는지 꼭 보세요)', dlgHowChain: ' (앞 단계에서 고른 줄. 이 화면에는 이름이 안 보여요)',
      tipPh: ' 입력칸에는 "{0}"라고 적혀 있어요.', tipOpts: ' 고를 수 있는 값: {0}', noObserver: '페이지를 읽는 스크립트를 불러오지 못했어요. ({0})',
      // v2: 가림(창 닫기 우회), 호버 복합 단계, 반복 감지, 관문 안내
      fixedCover: '화면에 붙어 있는 메뉴가 안내할 곳을 일부 가려요. 테두리 안에서 보이는 부분을 누르거나 화면을 조금 움직이세요.',
      detourTitle: '먼저 이 창을 닫으세요', detourTip: "'{0}' 버튼을 누르면 창이 닫혀요.", detourTipX: '창의 닫기 버튼을 누르세요. 위치는 {0}.',
      escHint: ' Esc 키로도 닫힐 수 있어요.', detourThen: '창이 닫히면 이 단계로 돌아가요. {0}',
      detourEsc: '창이 안내할 곳을 가리고 있어요. Esc 키를 눌러 창을 닫아 보세요. 닫히면 이어서 안내해요.',
      detourConsent: '동의 창이 안내할 곳을 가리고 있어요. 동의할지는 직접 고르세요. 안내는 어느 버튼도 가리키지 않고, 고른 뒤에 이어서 안내해요.',
      hoverTip: "'{0}' 위에 마우스를 올려 두세요. 메뉴가 열리면 다음 항목에 테두리가 생겨요.", hoverTipX: '표시된 메뉴 위에 마우스를 올려 두세요. 메뉴가 열리면 다음 항목에 테두리가 생겨요.',
      hoverNoClick: ' 누르지 말고 올려만 두세요. 누르면 다른 화면으로 넘어가요.', hoverAgain: "메뉴가 닫혔어요. '{0}' 위에 다시 마우스를 올려 두세요.",
      hoverAgainX: '메뉴가 닫혔어요. 표시된 메뉴 위에 다시 마우스를 올려 두세요.',
      kbOpen: '키보드로 메뉴 열기', kbHint: '메뉴로 포커스를 옮겼어요. ↓ 키를 눌러 펼치세요.', kbHintEnter: ' Enter를 누르면 다른 화면으로 넘어가요.',
      direct: '바로 가기', directNote: '메뉴가 열리지 않으면 "바로 가기"로 그 화면 주소를 바로 열 수 있어요.',
      repeatLost: '같은 단계를 세 번 안내했는데 앞으로 가지 못했어요. 화면이 지도와 다를 수 있어요. 아래에서 고르세요.',
      routeShow: '가는 길 보기', routeHide: '가는 길 접기', routeNow: ' ← 지금', stopHere: '안내 그만하기', notSure: '길을 잃었어요',
      gateBadge_auth: '로그인 화면', gateBadge_apply: '신청 화면', gateBadge_pay: '결제 화면',
      gate_auth: '누르면 로그인 화면으로 가요. 아이디와 비밀번호는 직접 입력하고, 안내는 거기서 멈춰요.',
      gate_apply: '누르면 신청서 화면으로 가요. 내용을 보내기 전에는 아무 일도 일어나지 않아요.',
      gate_pay: '누르면 결제 화면으로 가요. 결제 정보는 직접 입력하세요.',
      placeScreen: '화면 {0}', placeIn: ', {0} 안', placeIcon: '의 아이콘', placeTip: ' (이름 없는 요소: {0})',
      pos: [['왼쪽 위', '위쪽 가운데', '오른쪽 위'], ['왼쪽', '가운데', '오른쪽'], ['왼쪽 아래', '아래쪽 가운데', '오른쪽 아래']],
      region: { banner: '머리글', navigation: '메뉴', main: '본문', contentinfo: '바닥글', search: '검색 영역', complementary: '옆 칸',
        dialog: '창', alertdialog: '창', form: '입력 양식', region: '구역' }
    },
    en: {
      fabAria: 'Help: open the step-by-step guide', title: 'Guide', close: 'Close',
      closeAria: 'Close the guide', askLabel: 'What you want to do',
      askPh: 'e.g. cancel an order', voice: 'Voice', voiceSoon: 'Uses the browser’s speech recognition (Chrome sends audio to its recognition service)', voiceAria: 'Speak your request',
      voiceOn: 'Listening. Press to stop', voiceErrDenied: 'Microphone access is needed. Allow it in the site settings next to the address bar', voiceErrNone: 'Didn’t hear anything. Press and speak again',
      voiceErrMic: 'No microphone found', voiceErrNet: 'Couldn’t reach speech recognition. Type your request instead', voiceErr: 'Voice input failed. Type your request instead', howAria: 'How the guide works',
      find: 'Search', candsH: 'Matches', previewH: 'Route', start: 'Start guide',
      barAria: 'Step guide', stop: 'Stop', dlgTitle: 'This can’t be undone',
      dlgTitleUnk: 'This may not be reversible', ack: 'I understand this cannot be undone', ackUnk: 'I understand this may not be reversible',
      show: 'Show the button', cancel: 'Cancel',
      dlgSmall: 'You press the button yourself. The guide never presses it for you.', dlgNext: 'Next step', dlgPicked: 'Selected item: {0}', dlgItem: 'Target item: {0}',
      timeout: 'Request timed out', noServer: 'Could not reach the server. ({0})', expired: 'The guide session ended. Search again to start over.',
      lostNone: 'This page is not on the map. Search again from here or go to the start page.',
      lostDiff: 'This page looks very different from the expected one. Search again from here or go to the start page.',
      noRoute: 'The map has no route from here to the goal.',
      loop: 'The route is going in circles. The site may have changed since the map was made. Search again from here or go to the start page.',
      replanned: 'This is a different page, so the route was found again from here.',
      restarted: 'Found a new route from this page.',
      restartNoRoute: 'This page is not on the map, so there is no route from here. Go to the start page and search again.',
      back: 'This is an earlier step. The guide continues from here.', onTrack: '',
      looksDiff: 'This page looks a little different from the map. Check the marked item before you press it.',
      miss: 'The item for this step is not on this page. Check the page, then press "Check again".',
      similar: 'The marked item has a slightly different name from the map. Check it before you press it.',
      doneAction: 'You pressed it. Check the result on the site. The guide ends here.',
      doneState: 'You have arrived. The guide ends here.',
      confirmAgain: 'The confirmation expired. Confirm again in the dialog.',
      polluted: 'This page changed built-in browser functions, so the guide may be wrong.',
      neutralized: 'This page changed some built-in browser functions. The guide works around them.',
      searching: 'Searching…', notFound: 'No match on this site map. Try other words.',
      optMissing: 'This site does not offer \'{1}\' for {0}. Available: {2}{3}', optSeen: ' (as seen when the map was built)', routing: 'Finding a route…',
      chooseNoRoute: 'The map has no route from here to that task.', nSteps: '{0} steps', unreachable: 'Not reachable from here',
      irrev: 'Cannot be undone', needConfirm: 'Needs confirmation', unknownResult: 'Unknown result', already: 'You are already on that page.',
      lastWarn: 'The last step is shown only after you confirm it. You press the button yourself.', screenOf: '{0} page',
      done: 'Guide finished', lost: 'Lost', stepOf: 'Step {0} of {1}', closeBar: 'Close',
      moreCands: '{0} more matches', lessCands: 'Show fewer', goal: 'Goal', next: 'Next',
      toHome: 'Back to start', howH: 'How the guide works', how1: 'It finds a route on the site map and marks one step at a time',
      how2: 'You press every button yourself', how3: 'Steps that can’t be undone ask you to confirm first', recentH: 'Recent',
      min: 'Minimize', minAria: 'Minimize the guide card', resumeAria: 'Open the guide card, step {0} of {1}', nextLast: 'Last step', goto: 'Go to marked item', gotoAria: 'Move keyboard focus to the marked item',
      restart: 'Search again from here', home: 'Go to start page', retry: 'Check again', filled: 'Done typing',
      imLost: "I'm lost", imLostAria: "I'm lost: find the route again from this page",
      pickQ: 'Which item? The row you pick gets marked.', pickFilterAria: 'Find an item by name',
      pickFilterPh: 'Find by name', pickNone: 'No matching items.',
      pickTie: 'Several items look like your request. Pick the right row (closest ones are at the top).',
      pickNoInst: 'Your request does not say which item. Pick the right row.',
      pickCross: 'Could not check which row matches \'{0}\' by its text. Pick the right row yourself.',
      absent: '\'{0}\' is not in this list. Try another page or the search, or pick from the list yourself.',
      absentPick: 'Pick from the list', absentTitle: 'Not in this list',
      mismatch: 'You asked for \'{0}\', but the item this step acts on is \'{1}\'. The guide stopped.',
      mismatchTitle: 'Different item', mismatchUse: 'This is the right item', mismatchAgain: 'Find again from here',
      walkNext: '\'{0}\' is not on this page, so we look at the next page. Press the marked link.',
      walkList: '\'{0}\' is not in this list, so we look in another list.',
      boundText: 'Press \'{0}\' in the list', dlgTarget: 'Acts on: {0}', dlgHowUser: ' (you picked it)', dlgHowLex: ' (matches \'{0}\')',
      dlgHowLlm: ' (picked as the item that means the same as your request; check it)', dlgHowChain: ' (the row picked in an earlier step; this page does not show its name)',
      tipPh: ' The field says "{0}".', tipOpts: ' Possible values: {0}', noObserver: 'Could not load the page reader script. ({0})',
      fixedCover: 'A menu fixed to the screen covers part of the marked item. Press the visible part inside the ring or scroll a little.',
      detourTitle: 'Close this dialog first', detourTip: "Press '{0}' to close it.", detourTipX: 'Press the close button of the dialog, at the {0}.',
      escHint: ' The Esc key may also close it.', detourThen: 'When it closes, the guide returns to this step. {0}',
      detourEsc: 'A dialog covers the part of the page the guide points to. Press Esc to close it. The guide continues when it is gone.',
      detourConsent: 'A consent banner covers the page. Choose yourself. The guide does not point at either button and continues after you choose.',
      hoverTip: "Rest the mouse on '{0}'. When the menu opens, the next item gets marked.", hoverTipX: 'Rest the mouse on the marked menu. When it opens, the next item gets marked.',
      hoverNoClick: ' Do not click it, just hover. Clicking opens another page.', hoverAgain: "The menu closed. Rest the mouse on '{0}' again.",
      hoverAgainX: 'The menu closed. Rest the mouse on the marked menu again.',
      kbOpen: 'Open the menu with the keyboard', kbHint: 'The menu has keyboard focus. Press the Down arrow to open it.', kbHintEnter: ' Enter opens another page.',
      direct: 'Go there directly', directNote: 'Menu not opening? "Go there directly" opens that page by its address.',
      repeatLost: 'The same step was shown 3 times without progress. The page may differ from the map. Choose below.',
      routeShow: 'Show route', routeHide: 'Hide route', routeNow: ' ← now', stopHere: 'Stop the guide', notSure: 'Lost',
      gateBadge_auth: 'Sign-in page', gateBadge_apply: 'Application form', gateBadge_pay: 'Payment page',
      gate_auth: 'This opens a sign-in page. Type your ID and password yourself. The guide stops there.',
      gate_apply: 'This opens an application form. Nothing is sent until you submit it.',
      gate_pay: 'This opens a payment page. Enter payment details yourself.',
      placeScreen: '{0} of the screen', placeIn: ', in the {0}', placeIcon: ', icon', placeTip: ' (unnamed element: {0})',
      pos: [['top left', 'top centre', 'top right'], ['left', 'centre', 'right'], ['bottom left', 'bottom centre', 'bottom right']],
      region: { banner: 'header', navigation: 'menu', main: 'main content', contentinfo: 'footer', search: 'search area',
        complementary: 'side panel', dialog: 'dialog', alertdialog: 'dialog', form: 'form', region: 'section' }
    }
  };
  var LANG = STR[cfg.lang] ? cfg.lang : 'ko';
  function t(k) {
    var s = STR[LANG][k], i;
    for (i = 1; i < arguments.length; i++) s = s.split('{' + (i - 1) + '}').join(String(arguments[i]));
    return s;
  }
  function esc(x) { return String(x).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'); }
  var send = cfg.transport || function (path, body) {
    return fetch(cfg.server + path, { method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify(body), keepalive: path === '/session/event' || path === '/session/end' }).then(function (r) {
      return r.json().then(function (j) {
        if (!r.ok) { var e = new Error(j.detail || r.status); e.status = r.status; throw e; }
        return j;
      });
    });
  };
  var TIMEOUT_MS = 8000;
  function api(path, body) {   // 서버가 멈춰도 안내가 영원히 '확인 중'에 걸리지 않게
    return Promise.race([send(path, body), new Promise(function (_, rej) {
      setTimeout(function () { rej(new Error(t('timeout'))); }, TIMEOUT_MS);
    })]);
  }
  function sapi(path, body) { return api('/session' + path, Object.assign({ token: S.token }, body || {})); }
  function noop() { /* 기록 실패는 안내를 막지 않음 */ }
  var KEY = 'axis-widget:' + cfg.site;

  // ───────────── 깨끗한 내장 함수 (운영자 모드: 페이지가 먼저 바꿔 둔 addEventListener/attachShadow를 피함, 최선) ─────────────
  // 관측기와 같은 방법: 숨긴 about:blank iframe realm에서 꺼내 쓰고 iframe은 바로 지운다. 확장(격리 월드)에서도 똑같이 한다
  // (페이지가 window.chrome을 꾸며 '확장인 척'해서 이 길을 끄지 못하게).
  var N = natives();
  function natives() {
    var n = { listen: EventTarget.prototype.addEventListener, unlisten: EventTarget.prototype.removeEventListener,
      attach: Element.prototype.attachShadow, trusted: null,
      apply: function (f, o, a) { return f.apply(o, a); }, how: 'page' };
    var f = null;
    try {
      f = document.createElement('iframe');
      f.setAttribute('aria-hidden', 'true'); f.setAttribute('tabindex', '-1');
      f.style.cssText = 'display:none!important';
      document.documentElement.appendChild(f);
      var W = f.contentWindow;
      if (W && W.EventTarget !== G.EventTarget) {
        n.listen = W.EventTarget.prototype.addEventListener;
        n.unlisten = W.EventTarget.prototype.removeEventListener;
        n.attach = W.Element.prototype.attachShadow;
        n.trusted = W.Object.getOwnPropertyDescriptor(new W.Event('x'), 'isTrusted').get;
        n.apply = W.Reflect.apply;
        n.how = 'clean';
      }
    } catch (e) { /* 못 만들면 페이지 realm 함수 그대로 */ }
    try { if (f && f.parentNode) f.parentNode.removeChild(f); } catch (e) { /* ignore */ }
    return n;
  }
  // 진짜 사용자 입력만: 가짜 객체({isTrusted:true})는 깨끗한 getter가 TypeError를 내서 걸러진다
  function isTrusted(e) {
    try { return (N.trusted ? N.apply(N.trusted, e, []) : e.isTrusted) === true; } catch (x) { return false; }
  }
  function listen(target, type, fn, opt) {   // 위젯 자기 버튼/입력: isTrusted 아닌 이벤트는 무시
    N.apply(N.listen, target, [type, function (e) { if (isTrusted(e)) return fn.call(this, e); }, opt]);
  }

  // ───────────── 저장소: 불투명한 세션 토큰 하나만 (확장은 cfg.store = chrome.storage.session 경유) ─────────────
  var store = cfg.store || {
    get: function (k) { try { return Promise.resolve(sessionStorage.getItem(k)); } catch (e) { return Promise.resolve(null); } },
    set: function (k, v) { try { sessionStorage.setItem(k, v); } catch (e) { /* 저장 못 해도 이 페이지 안에서는 동작 */ } return Promise.resolve(); },
    remove: function (k) { try { sessionStorage.removeItem(k); } catch (e) { /* ignore */ } return Promise.resolve(); }
  };

  // ───────────── 상태 (메모리에만. 진짜 상태는 서버 세션) ─────────────
  var S = fresh();
  function fresh() {
    return { phase: 'closed', query: '', token: null, sid: null, result: null, plan: null, pos: 0, rev: 0, step: null,
      picked: {}, nonce: null, filledNow: null, tier: null, msg: '', lastDid: null, lat: {}, entryUrl: null,
      nextStep: null, prevStep: null, stuck: false, showRoute: false, slotList: null, pickConfirm: false,
      live: null, bindRes: {}, linkPick: {}, target: null, pickNote: '', absent: null, mismatch: null, walkEl: null, bindHow: null };
  }
  function save() { if (S.token) store.set(KEY, S.token).catch(noop); }
  function forget() { store.remove(KEY).catch(noop); }
  // 서버 view -> 메모리 상태. 경로 판(rev)이 바뀌면 고른 항목도 버린다
  function apply(v) {
    if (v.rev !== S.rev) { S.picked = {}; S.linkPick = {}; S.bindRes = {}; }
    Object.keys(v.picked || {}).forEach(function (k) { S.picked[k] = v.picked[k]; });
    S.rev = v.rev; S.plan = v.plan; S.pos = v.pos; S.step = v.step; S.nonce = v.nonce || null;
    S.nextStep = v.next_step || null;   // 호버 단계일 때만: 펼쳐질 메뉴 안 다음 요소(확인 필요한 단계면 locator 없음)
    S.prevStep = v.prev_step || null;   // 메뉴 안 단계일 때만: 앞 호버 단계(부모). 메뉴가 닫혔으면 부모를 다시 가리킴
    S.slotList = v.slot_list || null;   // 확인 전 묶음 슬롯 단계: 항목 목록용(이름 없음). 항목을 먼저 고르고 그 항목으로 확인 창
    S.entryUrl = v.entry_url || S.entryUrl;
    S.live = v.live || null;            // (design-v2 2단계) 서버가 live 묶기를 켰을 때만: 요청 대상 구절, 이 단계에서 통과한 대상
    S.formPos = !!v.form_pos;
    if (S.live && S.live.target) S.target = S.target && (S.target.text === S.live.target || S.target.fp === S.live.target) ? S.target : { text: S.live.target, how: null };
    else S.target = null;
    S.phase = v.phase === 'preview' ? 'preview' : v.phase;
  }

  // ───────────── 관측기 ─────────────
  function ensureObserver() {
    if (typeof G.axisObserve === 'function') return Promise.resolve();   // 같은 이름 요소로 덮인 전역은 무시
    return new Promise(function (res, rej) {
      var s = document.createElement('script');
      s.src = cfg.server + '/observer.js';
      s.onload = function () { res(); };
      s.onerror = function () { rej(new Error('observer.js load failed')); };
      (document.head || document.documentElement).appendChild(s);
    });
  }
  function snap() {
    var t = performance.now();
    var o = G.axisObserve({ debug: true });
    return { obs: o, nodes: G.__axisObsNodes || [], ms: performance.now() - t };
  }
  function brief(o) { return { url: o.url, ui: o.ui, signature: o.signature }; }

  // locator → 실제 요소. 관측기 resolve(role+이름+within+nth) → css → xpath. 슬롯은 같은 후보 중 고른 이름.
  function sameWithin(a, b) {
    var m = G.axisObserve.mask;
    if (a.length !== b.length) return false;
    for (var i = 0; i < a.length; i++) if (a[i].role !== b[i].role || m(a[i].name || '') !== m(b[i].name || '')) return false;
    return true;
  }
  function slotItems(loc, o, nodes) {
    // 빌더 slot 바인딩과 같은 규칙: 같은 role + within + frame, AX에 포함, locator.css(묶음 css)에 맞는 것
    var c = o.elements.filter(function (e) {
      return e.vis.ax_included && (e.role || null) === (loc.role || null) &&
        (loc.frame_path || []).join('>') === e.frame_path.join('>') && sameWithin(e.within, loc.within || []);
    });
    if (loc.css) {
      var byCss = c.filter(function (e) { try { return nodes[e.i].matches(loc.css); } catch (x) { return false; } });
      // 같은 이름 버튼 묶음('Renew' x 3)인데 빌더 묶음 css가 첫 멤버 id(#renew-103) 하나만 가리키는 경우: 같은 이름 형제를 다 넣는다
      var same = byCss.length === 1 ? c.filter(function (e) { return e.name && e.name === byCss[0].name; }) : [];
      if (same.length > 1) c = same;
      else if (byCss.length) c = byCss;
    }
    c = c.filter(function (e) { return e.vis.visible !== false && e.name; });
    // 고르기 목록에 보일 이름. 같은 이름이 여럿이면(행마다 같은 'Renew') 그 줄의 글자로 구분한다(이름만으로는 어느 줄인지 모름)
    var cnt = {}, seen = {};
    c.forEach(function (e) { cnt[e.name] = (cnt[e.name] || 0) + 1; });
    c.forEach(function (e) {
      var lb = e.name;
      if (cnt[e.name] > 1) {
        var n = nodes[e.i], row = n && n.closest && n.closest('li,tr,[role=row],[role=listitem],article,dd,p');
        var tx = row ? (row.innerText || row.textContent || '').replace(/\s+/g, ' ').trim() : '';
        lb = tx && tx !== e.name ? tx.slice(0, 80) : e.name;
      }
      seen[lb] = (seen[lb] || 0) + 1;
      e.label = seen[lb] > 1 ? lb + ' (' + seen[lb] + ')' : lb;
    });
    return c;
  }
  function inSlotCss(items, loc, nodes) {
    if (!loc.css) return items.length > 0;
    return items.some(function (e) { try { return nodes[e.i].matches(loc.css); } catch (x) { return false; } });
  }
  // ───────────── (design-v2 2단계) live 항목 묶기: 서버 view.live가 있을 때만 ─────────────
  // 항목 단계(step.bind = slot | link)에서 지금 페이지의 후보 줄 {i, name, row, label}을 /session/bind로 보낸다. 서버가 요청 대상과
  // 글자로 맞춰 '분명히 한 줄'일 때만 묶고, 비슷하면 위에 둔 고르기, 대상 없는 요청이면 묻기, 없으면 '목록에 없어요'.
  // 확인 단계(step.target_check)는 누를 대상의 지문(고른 줄 글자 또는 화면 제목)을 보내 통과해야 확인 창을 그린다.
  function rowText(n) {
    var row = n && n.closest && n.closest('li,tr,[role=row],[role=listitem],article,dd');
    return row ? (row.innerText || row.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 300) : '';
  }
  function linkItems(step, o, nodes) {   // 이름 있는 링크 단계: 지도 링크와 같은 목록(ul/ol/table) 안의 보이는 링크
    var loc = step.locator;
    if (!loc) return [];
    var r = G.axisObserve.resolve(loc, o), base = r.index != null ? nodes[r.index] : null;
    var box = base && base.closest && base.closest('ul,ol,table,[role=list],[role=grid]');
    if (!box) return [];
    var c = o.elements.filter(function (e) {
      var n = nodes[e.i];
      return e.role === 'link' && e.name && n && box.contains(n) && e.vis.visible !== false;
    }), cnt = {};
    c.forEach(function (e) { cnt[e.name] = (cnt[e.name] || 0) + 1; });
    return c.map(function (e) {   // 줄마다 같은 이름('예약하기')이면 줄 글자로 구분(slotItems와 같은 규칙)
      var tx = cnt[e.name] > 1 ? rowText(nodes[e.i]) : '';
      e.label = tx && tx !== e.name ? tx.slice(0, 80) : e.name;
      return e;
    });
  }
  function bindItems(step, sn) {
    if (step.bind === 'slot') { var loc = step.locator || S.slotList; return loc ? slotItems(loc, sn.obs, sn.nodes) : []; }
    if (step.bind === 'link') return linkItems(step, sn.obs, sn.nodes);
    return [];
  }
  function pagerLink() {   // 이 목록의 '다음 쪽' 링크(보이는 것): 이름/aria-label이 Next·다음·›·», 또는 aria-current 쪽 다음 숫자
    var navs = document.querySelectorAll('nav, [role=navigation]');
    for (var k = 0; k < navs.length; k++) {
      var as = Array.prototype.slice.call(navs[k].querySelectorAll('a[href]')).filter(shown);
      var nx = as.filter(function (a) { return /^(next|다음|›|»|>)/i.test((a.textContent || '').trim()) || /next|다음/i.test(a.getAttribute('aria-label') || ''); })[0];
      if (nx) return nx;
      var c = navs[k].querySelector('[aria-current=page]'), j = as.indexOf(c);
      if (j >= 0 && as[j + 1] && /^\d+$/.test((as[j + 1].textContent || '').trim())) return as[j + 1];
    }
    return null;
  }
  function fingerprint(step) {   // 확인 단계 대상의 live 지문: 고른 줄 글자(묶음 슬롯 단계) 또는 화면 제목(첫 h1)
    var pk = S.picked[step.idx];
    if (step.bind === 'slot' && pk) return String(pk).slice(0, 300);
    var h = Array.prototype.filter.call(document.querySelectorAll('main h1, h1'), shown)[0];
    return ((h && (h.innerText || h.textContent)) || document.title || '').replace(/\s+/g, ' ').trim().slice(0, 300);
  }
  function formNames() {   // 본문(main) 폼 안 보이는 입력칸·선택 상자·버튼의 접근 이름(최대 60, 값은 안 보냄)
    var scope = document.querySelector('main') || document.body, out = [];
    Array.prototype.forEach.call(scope.querySelectorAll('form input, form select, form textarea, form button'), function (e) {
      if (out.length < 60 && e.type !== 'hidden' && shown(e)) { var n = nameOf(e); if (n && out.indexOf(n) < 0) out.push(n.slice(0, 80)); }
    });
    return out;
  }
  function bindKey(step) { return S.rev + ':' + S.pos + ':' + step.idx; }
  function liveOwns(step) { var b = S.live && S.bindRes[bindKey(step)]; return !!b && b.r.status !== 'skip' && b.r.status !== 'empty'; }
  function liveBind(sn, step, items, ev, lat, t0, note, alreadyLogged) {
    var key = bindKey(step), my = epoch, tb = performance.now();
    var rows = items.slice(0, 120).map(function (e, k) {
      return { i: k, name: (e.name || '').slice(0, 200), row: rowText(sn.nodes[e.i]), label: (e.label || '').slice(0, 300) };
    });
    var pg = S.live.walk && step.bind === 'slot' ? pagerLink() : null;
    S.bindRes[key] = { r: { status: 'asking' } };
    return sapi('/bind', { pos: S.pos, action_id: step.action_id, kind: 'item', rows: rows, pager: !!pg }).then(function (r) {
      if (my !== epoch) return;
      lat.bind_ms = performance.now() - tb;
      if (r.llm_calls) S.bindLlm = (S.bindLlm || 0) + r.llm_calls;
      if (r.walk === 'list' && r.view) {   // 다른 목록으로 돌아가는 새 경로(서버가 판을 바꿈)
        apply(r.view); S.bindRes = {};
        setTier('green', t('walkList', r.want || S.live.want));
        return showStep(snap(), ev, lat, t0, note, alreadyLogged);
      }
      S.bindRes[key] = { r: r, pager: r.walk === 'next' };
      var ab = applyBind(sn, step, items, ev, lat, t0, note, alreadyLogged);
      return ab !== null ? ab : showStep(sn, ev, lat, t0, note, alreadyLogged);   // 묶지 않음(쪽 넘김 목록, 링크 단계): 예전 길
    }, function (err) {
      if (my !== epoch) return;
      if (err.status === 401) return expired();
      S.bindRes[key] = { r: { status: 'empty' } };      // 서버가 못 받음: 예전 길(사용자가 고름)
      return showStep(sn, ev, lat, t0, note, alreadyLogged);
    });
  }
  // 묶기 결과를 지금 화면에 적용(같은 단계에 다시 와도 서버에 다시 묻지 않음, 페이지가 바뀌면 새 위젯이라 다시 물음)
  function applyBind(sn, step, items, ev, lat, t0, note, alreadyLogged) {
    var b = S.bindRes[bindKey(step)], r = b.r, want = r.want || (S.live && S.live.want) || '';
    function done() { render(); if (!alreadyLogged) post(ev, lat, t0, note, 'ok'); }
    if (b.pager) {
      var pg = pagerLink();
      if (pg) {
        S.phase = 'guide'; clearHl(); S.walkEl = pg;
        setTier('green', t('walkNext', want));
        drawRing(pg, step, t('walkNext', want), '');
        return done();
      }
    }
    if (r.status === 'unique' && items[r.choice]) {
      if (step.bind === 'slot') S.picked[step.idx] = items[r.choice].label; else S.linkPick[step.idx] = items[r.choice].label;
      step.text = t('boundText', items[r.choice].label);   // 지도 첫 표본 이름 대신 묶은 줄
      S.bindHow = r.how;
      return showStep(sn, ev, lat, t0, note, alreadyLogged);
    }
    if (!step.bind_strict) return null;   // 위험 대상이 없는 경로(정보 요청의 메뉴 슬롯 등): 묶이면 쓰고 아니면 예전 길
    if ((step.bind === 'slot' && ['tie', 'noinst', 'cross', 'weak'].indexOf(r.status) >= 0) ||
        (step.bind_ask && (r.status === 'tie' || r.status === 'noinst'))) {   // 링크 단계가 바로 확인 대상 화면으로 감: 묻기
      var top = (r.top || []).filter(function (k) { return items[k]; });
      var order = top.concat(items.map(function (_, k) { return k; }).filter(function (k) { return top.indexOf(k) < 0; }));
      clearHl(); S.pickConfirm = S.phase === 'confirm'; S.phase = 'pick';
      S.pickNote = r.status === 'tie' ? t('pickTie') : r.status === 'noinst' ? t('pickNoInst') : t('pickCross', want);   // cross/weak
      S.pickItems = order.map(function (k) { return items[k].label; }).slice(0, 50);
      pickEls = order.map(function (k) { return sn.nodes[items[k].i]; }).slice(0, 50);
      return done();
    }
    if (step.bind === 'slot' && r.status === 'none') {
      clearHl(); S.phase = 'absent'; setTier('yellow', '');
      S.absent = { want: want, items: items.map(function (e) { return e.label; }).slice(0, 50) };
      absentEls = items.map(function (e) { return sn.nodes[e.i]; }).slice(0, 50);
      return done();
    }
    return null;   // skip / empty / link 단계 tie·none: 예전 길(지도 링크, 사용자가 고르기)
  }
  function liveTarget(sn, step, ev, lat, t0, note, alreadyLogged) {
    var key = 't:' + bindKey(step), my = epoch, fp = fingerprint(step), tb = performance.now();
    S.bindRes[key] = { r: { status: 'asking' } };
    return sapi('/bind', { pos: S.pos, action_id: step.action_id, kind: 'target', fp: fp }).then(function (r) {
      if (my !== epoch) return;
      lat.target_ms = performance.now() - tb;
      S.bindRes[key] = { r: r };
      if (r.ok) { S.target = { text: r.target, how: r.how, fp: r.fp || r.target }; if (S.live) S.live.target = r.fp || r.target; return showStep(sn, ev, lat, t0, note, alreadyLogged); }
      clearHl(); S.phase = 'mismatch'; S.mismatch = { want: r.want || (S.live && S.live.want) || '', fp: r.target || fp };
      setTier('red', '');
      render(); if (!alreadyLogged) post(ev, lat, t0, note, 'ok');
    }, function (err) {
      if (my !== epoch) return;
      if (err.status === 401) return expired();
      clearHl(); S.phase = 'mismatch'; S.mismatch = { want: (S.live && S.live.want) || '', fp: fp };   // 대조 못 함 = 확인 안 줌(서버도 안 받음)
      render();
    });
  }
  function ground(step, o, nodes) {
    var loc = step.locator;
    if (!loc) return { el: null, result: 'miss', via: null };
    var lp = S.live && step.bind === 'link' && (S.linkPick[step.idx] || S.picked[step.idx]);
    if (lp) {   // (design-v2 2단계) 같은 목록의 다른 줄로 묶음 / 사용자가 고름
      var li = linkItems(step, o, nodes).filter(function (e) { return e.label === lp; })[0];
      if (li) return { el: nodes[li.i], result: 'slot_bound', via: 'slot' };
    }
    if (loc.name_match === 'slot') {
      var want = S.picked[step.idx];
      var items = slotItems(loc, o, nodes);
      var hit = items.filter(function (e) { return e.label === want; })[0];
      return hit ? { el: nodes[hit.i], result: 'slot_bound', via: 'slot' } : { el: null, result: 'miss', via: 'slot', items: items };
    }
    var r = G.axisObserve.resolve(loc, o);
    if (r.index != null && nodes[r.index]) return { el: nodes[r.index], result: 'exact', via: 'role_name' };
    try {   // 폴백 css가 여러 요소(행마다 같은 버튼)에 맞으면 엉뚱한 줄을 가리킬 수 있어서 딱 하나일 때만
      var cs = !loc.css ? [] : G.axisObserve.queryCss ? G.axisObserve.queryCss(loc) : document.querySelectorAll(loc.css);   // frame/shadow 경로 따라감
      if (cs.length === 1 && sameElement(cs[0], loc, o, nodes)) return { el: cs[0], result: 'fuzzy', via: 'css' };
    } catch (x) { /* bad css */ }
    try {
      var x = loc.xpath && document.evaluate(loc.xpath, document, null, 9, null).singleNodeValue;
      if (x && sameElement(x, loc, o, nodes)) return { el: x, result: 'fuzzy', via: 'xpath' };
    } catch (x2) { /* bad xpath */ }
    return { el: null, result: 'miss', via: null };     // → /verify(노랑, 비가역은 서버가 대체 안 줌) 또는 빨강
  }
  // 위치(css/xpath) 폴백은 자리만 같은 다른 요소를 집을 수 있다(메뉴 앞에 링크가 끼면 'Dashboard'를 초록으로, 리뷰 1).
  // 관측기가 본 role과 (마스킹한) 이름이 locator와 같을 때만 같은 요소로 본다(within/nth만 바뀐 경우)
  function sameElement(el, loc, o, nodes) {
    var m = G.axisObserve.mask;
    for (var i = 0; i < o.elements.length; i++) {
      var e = o.elements[i];
      if (nodes[e.i] === el) return (e.role || null) === (loc.role || null) && m(e.name || '') === m(loc.name || '');
    }
    return false;
  }

  // ───────────── UI (Shadow DOM, <html> 바로 아래에 붙여서 관측기(body만 봄)에 안 잡힘) ─────────────
  var host = document.createElement('axis-help');
  // CSSOM으로(엄격한 CSP style-src에서도 됨. setAttribute('style')은 막힘, 측정)
  host.style.setProperty('all', 'initial', 'important');
  host.style.setProperty('display', 'block', 'important');
  host.setAttribute('lang', LANG);
  host.setAttribute('data-lang', LANG);
  // closed: 페이지가 위젯 입력칸/버튼에 손대지 못하게. 테스트(data-axis-test / config.test)만 open
  var root = N.apply(N.attach, host, [{ mode: TEST ? 'open' : 'closed' }]);
  // 모양(docs/ui-redesign.md, 2차 2026-11-07, 색은 2026-12 브랜드 토큰 brand/colors.css로): 흰 바탕 + 오렌지 포인트 하나(글자·버튼용 #C2410C, 안내 테두리 #FF5A1F), 런처·주 버튼은 잉크 #262A36, 위험은 빨강 한 가지. 반경 8/12/16/20/32/44, 원형 50%.
  // 전환 150/300ms cubic-bezier(.3,0,0,1). 떠 있는 표면은 흰 카드 + 얇은 검정 8% 선 + 그림자(흰 페이지에 묻히지 않게, 어두운 페이지에서도 흰 카드).
  // 글자: 버튼·입력 16px 이상, 보조 글자 13px 이상, 대비 4.5:1 이상. 쌓임: 테두리 2147483644 < 말풍선 2147483645 < 버튼·패널·카드 2147483646 < 확인 창 2147483647.
  // 스타일은 widget/axis-widget.css에 있다. tools/build_widget.py가 이 자리(__AXIS_CSS__)를 CSS 문자열로 바꿔 axis-widget.js를 만든다.
  var CSS = ":host {all:initial;color-scheme:light;--bg:#fff;--bg-2:#f5f5f7;--bg-3:#ebebee;--line:rgba(0,0,0,.08);--line-2:rgba(0,0,0,.15);--text:#242428;--text-2:#46474a;--muted:#5e5f64;--point:#C2410C;--point-2:#9A3412;--point-ink:#C2410C;--point-10:#FFF1EB;--point-20:#FFE0D1;--ring:#FF5A1F;--ring-glow:rgba(255,90,31,.22);--brand-ink:#14171F;--brand-ink-2:#262A36;--danger:#d1343f;--danger-2:#b42a34;--danger-ink:#c12e39;--danger-10:#fcedee;--ok:#1f7a40;--warn:#a65300;--warn-ring:#B7791F;--warn-10:#fdf1e3;--halo:#fff;--shadow:0 0 0 1px rgba(0,0,0,.08),0 2px 6px rgba(0,0,0,.08),0 12px 32px rgba(0,0,0,.15);--shadow-s:0 0 0 1px rgba(0,0,0,.08),0 4px 12px rgba(0,0,0,.12);--sans:\"Pretendard\",\"Pretendard Std\",-apple-system,BlinkMacSystemFont,\"Apple SD Gothic Neo\",\"Noto Sans KR\",\"Malgun Gothic\",system-ui,sans-serif;--r8:8px;--r12:12px;--r16:16px;--r20:20px;--r32:32px;--r44:44px;--d1:150ms;--d2:300ms;--ease:cubic-bezier(.3,0,0,1)}* {box-sizing:border-box;font-family:var(--sans);letter-spacing:normal;text-transform:none;-webkit-font-smoothing:antialiased;word-break:keep-all;overflow-wrap:anywhere}[hidden] {display:none!important}.sr {position:absolute;width:1px;height:1px;margin:-1px;padding:0;border:0;overflow:hidden;clip:rect(0 0 0 0);clip-path:inset(50%);white-space:nowrap}.chip {display:inline-block;padding:0 7px;margin:0 1px;border-radius:var(--r8);background:var(--bg-3);color:var(--text);font-weight:600;line-height:1.45}.q {font-size:0}button {font:inherit;font-size:16px;font-weight:600;line-height:1.25;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:44px;padding:0 16px;border-radius:var(--r12);border:0;background:var(--bg-3);color:var(--text);transition:background-color var(--d1) var(--ease),color var(--d1) var(--ease),transform var(--d1) var(--ease)}button:hover {background:#e1e1e5}button:active {transform:scale(.98)}button:focus-visible,input:focus-visible,a:focus-visible,[tabindex]:focus-visible {outline:2px solid var(--point);outline-offset:2px;box-shadow:0 0 0 2px var(--halo),0 0 0 6px var(--halo)}button[disabled],button[disabled]:hover,button[disabled]:active {cursor:not-allowed;background:var(--bg-2);color:var(--muted);transform:none}button.primary {background:var(--brand-ink);color:#fff}button.primary:hover {background:var(--brand-ink-2)}button.primary[disabled] {background:var(--bg-3);color:var(--muted)}a.home {display:inline-flex;align-items:center;min-height:44px;padding:0 16px;border-radius:var(--r12);background:var(--bg-3);color:var(--text);font-size:16px;font-weight:600;text-decoration:none}a.home:hover {background:#e1e1e5}.fab {position:fixed;right:24px;bottom:24px;z-index:2147483646;width:56px;height:56px;min-width:56px;padding:0;border-radius:50%;background:var(--bg);color:var(--brand-ink);box-shadow:0 6px 16px rgba(0,0,0,.22),0 2px 4px rgba(0,0,0,.14);transition:background-color var(--d1) var(--ease),transform var(--d1) var(--ease),box-shadow var(--d1) var(--ease)}.fab:hover {background:var(--bg-2);transform:scale(1.04)}.fab[aria-expanded=true] {background:var(--bg);box-shadow:0 0 0 2px var(--halo),0 0 0 4px var(--ring),0 6px 16px rgba(0,0,0,.22)}.fab:focus-visible {outline:2px solid var(--ring);outline-offset:4px;box-shadow:0 0 0 4px var(--halo),0 0 0 8px var(--halo)}.fi {display:block;width:30px;height:30px;flex:none}:host([data-fabside=left]) .fab {right:auto;left:24px}.fdot {position:absolute;top:-2px;right:-2px;min-width:22px;height:22px;padding:0 6px;border-radius:var(--r44);background:#fff;color:var(--point-ink);font-size:13px;font-weight:700;line-height:22px;box-shadow:0 0 0 1px var(--line-2)}.panel {position:fixed;right:24px;bottom:96px;z-index:2147483646;width:min(380px,calc(100vw - 32px));max-height:calc(100vh - 120px);overflow:auto;overscroll-behavior:contain;background:var(--bg);color:var(--text-2);border-radius:var(--r20);box-shadow:var(--shadow);font-size:15px;line-height:1.5;padding-bottom:20px;transform-origin:bottom right;animation:axis-in var(--d2) var(--ease)}@keyframes axis-in {from {opacity:0;translate:0 8px}to {opacity:1;translate:0 0}}.panel:has(.preview:not([hidden])) {padding-bottom:0}.head {position:sticky;top:0;z-index:2;display:flex;align-items:center;gap:4px;padding:12px 10px 8px 20px;background:var(--bg);border-radius:var(--r20) var(--r20) 0 0}.head h2 {flex:1;margin:0;font-size:18px;font-weight:700;color:var(--text);letter-spacing:-.01em}.head .back + h2 {margin-left:2px}.ib {width:44px;padding:0;border-radius:50%;background:transparent}.ib:hover {background:var(--bg-2)}.ib::before {content:\"\";width:20px;height:20px;background:currentColor;-webkit-mask:var(--ic) center/contain no-repeat;mask:var(--ic) center/contain no-repeat}.info {--ic:url(\"data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27black%27 stroke-width=%272%27 stroke-linecap=%27round%27%3E%3Ccircle cx=%2712%27 cy=%2712%27 r=%279%27/%3E%3Cpath d=%27M12 11v5.2%27/%3E%3Ccircle cx=%2712%27 cy=%277.6%27 r=%271%27 fill=%27black%27 stroke=%27none%27/%3E%3C/svg%3E\");color:var(--muted)}.info[aria-expanded=true] {background:var(--bg-2);color:var(--text)}.x {--ic:url(\"data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27black%27 stroke-width=%272.2%27 stroke-linecap=%27round%27%3E%3Cpath d=%27M6 6l12 12M18 6 6 18%27/%3E%3C/svg%3E\")}.back {--ic:url(\"data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27black%27 stroke-width=%272.2%27 stroke-linecap=%27round%27 stroke-linejoin=%27round%27%3E%3Cpath d=%27M15 5l-7 7 7 7%27/%3E%3C/svg%3E\")}.min {--ic:url(\"data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27black%27 stroke-width=%272.2%27 stroke-linecap=%27round%27%3E%3Cpath d=%27M6 12h12%27/%3E%3C/svg%3E\")}.ask,.panel > .status,.panel > .integrity,.home,.cands,.preview {margin-left:20px;margin-right:20px}.ask {padding-top:4px}label {display:block;font-size:14px;font-weight:600;color:var(--text-2);margin:0 0 8px}.row {display:flex;gap:8px;align-items:center}.pill {display:flex;align-items:center;gap:4px;padding:4px 4px 4px 18px;border-radius:var(--r44);background:var(--bg-2);box-shadow:inset 0 0 0 1px var(--line);transition:box-shadow var(--d1) var(--ease),background-color var(--d1) var(--ease)}.pill:focus-within {background:var(--bg);box-shadow:inset 0 0 0 2px var(--point)}input[type=text] {flex:1;min-width:0;height:44px;font:inherit;font-size:16px;padding:0;border:0;background:transparent;color:var(--text)}input[type=text]::placeholder {color:var(--muted)}.pill input:focus-visible {outline:none;box-shadow:none}.voice {width:44px;padding:0;border-radius:50%;background:transparent;color:var(--muted)}.voice::before {content:\"\";width:20px;height:20px;background:currentColor;-webkit-mask:url(\"data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27black%27 stroke-width=%272%27 stroke-linecap=%27round%27%3E%3Crect x=%279%27 y=%273%27 width=%276%27 height=%2711%27 rx=%273%27/%3E%3Cpath d=%27M5 11a7 7 0 0 0 14 0M12 18v3%27/%3E%3C/svg%3E\") center/contain no-repeat;mask:url(\"data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27black%27 stroke-width=%272%27 stroke-linecap=%27round%27%3E%3Crect x=%279%27 y=%273%27 width=%276%27 height=%2711%27 rx=%273%27/%3E%3Cpath d=%27M5 11a7 7 0 0 0 14 0M12 18v3%27/%3E%3C/svg%3E\") center/contain no-repeat}.voice:hover {background:var(--bg-2)}.voice[aria-pressed=true] {background:var(--point-10);color:var(--point);animation:vpulse 1.2s ease-in-out infinite}@keyframes vpulse {50% {box-shadow:0 0 0 6px var(--ring-glow)}}@media (prefers-reduced-motion:reduce) {.voice[aria-pressed=true] {animation:none}}.go {width:44px;padding:0;border-radius:50%}.go::before {content:\"\";width:20px;height:20px;background:#fff;-webkit-mask:url(\"data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27black%27 stroke-width=%272.4%27 stroke-linecap=%27round%27 stroke-linejoin=%27round%27%3E%3Cpath d=%27M5 12h13M13 6l6 6-6 6%27/%3E%3C/svg%3E\") center/contain no-repeat;mask:url(\"data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27black%27 stroke-width=%272.4%27 stroke-linecap=%27round%27 stroke-linejoin=%27round%27%3E%3Cpath d=%27M5 12h13M13 6l6 6-6 6%27/%3E%3C/svg%3E\") center/contain no-repeat}:host([data-has-result]) .go {background:var(--bg-3)}:host([data-has-result]) .go::before {background:var(--text)}.status {margin-top:10px;margin-bottom:0;font-size:14px;color:var(--muted)}.status:empty {display:none}.note {margin:12px 0 0;padding:10px 12px;border-radius:var(--r12);background:var(--warn-10);font-size:14px;color:var(--text-2)}.panel > .note {margin-left:20px;margin-right:20px}:host([data-how]) .panel {overflow:visible}.howpop {position:absolute;z-index:3;top:52px;right:12px;width:min(300px,calc(100% - 24px));padding:10px 16px 6px;border-radius:var(--r16);background:var(--bg);box-shadow:var(--shadow)}.panel .howpop h3 {margin:0 0 4px}.howpop .how {padding:0;background:transparent}.howpop .how li {padding:6px 0}.home {margin-top:16px}.home h3,.panel h3 {display:flex;justify-content:space-between;align-items:baseline;gap:12px;margin:20px 0 8px;font-size:14px;font-weight:700;color:var(--text-2)}.home h3 {margin-top:0}.panel h3 .num {font-size:13px;font-weight:500;color:var(--muted)}.how {margin:0;padding:6px 0;list-style:none;border-radius:var(--r16);background:var(--bg-2)}.how li {display:flex;gap:10px;align-items:flex-start;padding:8px 16px;font-size:14px;color:var(--text-2)}.how li::before {content:\"\";flex:none;width:8px;height:8px;margin-top:7px;border-radius:50%;background:var(--point)}.how li.d::before {background:var(--danger)}.recent {margin-top:14px}.recent button {max-width:100%;justify-content:flex-start;border-radius:var(--r44);font-weight:500;padding:0 16px}ul,ol {margin:0;padding:0;list-style:none}ul.c {display:grid;gap:8px}ul.c button {width:100%;display:block;text-align:left;min-height:56px;padding:10px 14px;border-radius:var(--r16);background:var(--bg);box-shadow:inset 0 0 0 1px var(--line-2);font-size:16px;font-weight:600;color:var(--text)}ul.c button:hover {background:var(--bg-2)}ul.c button[aria-pressed=true] {background:var(--point-10);box-shadow:inset 0 0 0 2px var(--point)}ul.c button[disabled],ul.c button[disabled]:hover {background:var(--bg-2);box-shadow:none;color:var(--muted)}.sub {display:block;margin-top:2px;font-size:13px;font-weight:400;color:var(--muted);line-height:1.45}.irr {color:var(--danger-ink);font-weight:600}.cands .more {width:100%;margin-top:8px;border-radius:var(--r12);background:transparent;color:var(--point-ink);font-size:16px}.cands .more:hover {background:var(--point-10)}.preview ol {counter-reset:st;position:relative}.preview ol li {counter-increment:st;position:relative;padding:6px 0 14px 40px;font-size:15px;font-weight:600;color:var(--text)}.preview ol li::before {content:counter(st);position:absolute;left:0;top:4px;width:28px;height:28px;border-radius:50%;background:var(--point-10);color:var(--point-ink);font-size:14px;font-weight:700;display:flex;align-items:center;justify-content:center}.preview ol li::after {content:\"\";position:absolute;left:13px;top:36px;bottom:2px;width:2px;border-radius:2px;background:var(--bg-3)}.preview ol li:last-child::after {display:none}.preview ol li:has(.badge:not(.unk):not(.gate))::before {background:var(--danger);color:#fff}.preview .sub {margin-top:4px}.badge {display:inline-block;vertical-align:1px;margin-left:6px;padding:1px 9px;border-radius:var(--r44);background:var(--danger-10);color:var(--danger-ink);font-size:13px;font-weight:700;line-height:1.5;white-space:nowrap}.badge.unk {background:var(--warn-10);color:var(--warn)}.badge.gate {background:var(--point-10);color:var(--point-ink)}.warn {margin:4px 0 0;padding:10px 12px;border-radius:var(--r12);background:var(--bg-2);font-size:14px;color:var(--text-2)}.foot {position:sticky;bottom:0;z-index:1;margin:16px -20px 0;padding:12px 20px 20px;background:var(--bg);border-radius:0 0 var(--r20) var(--r20);box-shadow:0 -1px 0 var(--line)}.preview .start {width:100%;min-height:52px;border-radius:var(--r44);font-size:17px;font-weight:700}.bar {--tc:var(--ring);position:fixed;right:24px;bottom:24px;z-index:2147483646;width:min(372px,calc(100vw - 32px));max-height:min(64vh,calc(100vh - 48px));overflow:auto;overscroll-behavior:contain;background:var(--bg);color:var(--text-2);border-radius:var(--r20) var(--r20) 6px var(--r20);box-shadow:var(--shadow);padding:14px 16px 16px;font-size:15px;line-height:1.5;animation:axis-in var(--d2) var(--ease)}.bar[data-dock=tr] {top:24px;bottom:auto;border-radius:var(--r20) 6px var(--r20) var(--r20)}.bar[data-dock=bl] {right:auto;left:24px;border-radius:var(--r20) var(--r20) var(--r20) 6px}.bar[data-dock=tl] {right:auto;left:24px;top:24px;bottom:auto;border-radius:6px var(--r20) var(--r20) var(--r20)}.bar[data-t=yellow] {--tc:var(--warn)}.bar[data-t=red] {--tc:var(--danger)}.bar-top {display:flex;align-items:center;gap:6px;margin-right:-6px}.tier {width:8px;height:8px;flex:none;border-radius:50%;background:var(--muted)}.tier[data-t=green] {background:var(--ok)}.tier[data-t=yellow] {background:var(--warn-ring)}.tier[data-t=red] {background:var(--danger)}.count {flex:1;font-size:14px;font-weight:700;color:var(--text-2);font-variant-numeric:tabular-nums;white-space:nowrap}.bar-top .stop {padding:0 14px;border-radius:var(--r44)}.bar-top .min {width:44px}:host([data-phase=lost]) .prog {display:none}.prog {height:4px;margin:10px 0 0;border-radius:4px;background:var(--bg-3);overflow:hidden}.prog i {display:block;height:100%;width:var(--p,0%);border-radius:4px;background:var(--tc);transition:width var(--d2) var(--ease)}.bar .text {margin:12px 0 0;font-size:18px;font-weight:700;line-height:1.45;color:var(--text);letter-spacing:-.01em}.bar .text:empty {display:none}.bar .text:focus {outline:none}.bar .text:focus-visible {outline:2px solid var(--point);outline-offset:2px;border-radius:var(--r8)}.bar .hint {margin:4px 0 0;font-size:14px;color:var(--text-2)}.bar .hint:empty {display:none}.facts {margin:12px 0 0;padding:4px 12px;border-radius:var(--r12);background:var(--bg-2)}.facts:empty {display:none}.facts p {display:flex;gap:10px;margin:0;padding:6px 0;font-size:14px;color:var(--text-2)}.facts p + p {box-shadow:0 -1px 0 var(--line)}.facts b {flex:none;min-width:2.6em;font-weight:600;color:var(--muted)}.bar .gate {margin:10px 0 0;padding:10px 12px;border-radius:var(--r12);background:var(--point-10);font-size:14px;color:var(--point-ink)}.bar .msg {margin:10px 0 0;padding:10px 12px;border-radius:var(--r12);background:var(--bg-2);font-size:14px;color:var(--text)}.bar .msg:empty {display:none}.bar[data-t=yellow] .msg {background:var(--warn-10)}.bar[data-t=red] .msg {background:var(--danger-10)}.extra:empty {display:none}.extra {margin-top:12px}.extra .row {flex-wrap:wrap}.extra > .sub {margin:0 0 8px;font-size:14px}.extra button {border-radius:var(--r44)}.extra .filter {width:100%;height:44px;padding:0 16px;margin-bottom:8px;border-radius:var(--r44);background:var(--bg-2);box-shadow:inset 0 0 0 1px var(--line);font-size:16px}.picks {max-height:188px;overflow:auto;margin-top:4px;display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:6px;padding:2px}.pick {width:100%;justify-content:flex-start;text-align:left;border-radius:var(--r12);background:var(--bg-2);font-weight:600}.pick:hover {background:var(--point-10);color:var(--point-ink)}.route {margin:10px 0 0;counter-reset:rt}.route li {counter-increment:rt;position:relative;padding:4px 0 4px 28px;font-size:14px}.route li::before {content:counter(rt);position:absolute;left:0;top:4px;width:20px;height:20px;border-radius:50%;background:var(--bg-3);font-size:12px;font-weight:700;display:flex;align-items:center;justify-content:center}.route .now {font-weight:700;color:var(--text)}.ring {position:fixed;z-index:2147483644;pointer-events:none;border:3px solid var(--ring);border-radius:12px;box-shadow:inset 0 0 0 2px var(--halo),0 0 0 2px var(--halo),0 0 0 6px var(--ring-glow);transition:left var(--d1) var(--ease),top var(--d1) var(--ease),width var(--d1) var(--ease),height var(--d1) var(--ease)}.ring::after {content:\"\";position:absolute;inset:-3px;border:3px solid var(--ring);border-radius:inherit;opacity:0;pointer-events:none}.ring.arrive::after {animation:axis-arrive .45s var(--ease) 1}@keyframes axis-arrive {from {opacity:.8;transform:scale(1.15)}to {opacity:0;transform:scale(1)}}.ring.danger {border-color:var(--danger);box-shadow:inset 0 0 0 2px var(--halo),0 0 0 2px var(--halo),0 0 0 6px rgba(209,52,63,.2)}.ring.danger::after {border-color:var(--danger)}.ring.hover {border-style:dashed}.ring.hover::after {border-style:dashed}.ring.detour {border-color:var(--warn-ring);box-shadow:inset 0 0 0 2px var(--halo),0 0 0 2px var(--halo),0 0 0 6px rgba(183,121,31,.22)}.ring.detour::after {border-color:var(--warn-ring)}.ring2 {position:fixed;z-index:2147483644;pointer-events:none;border:3px solid var(--ring);border-radius:12px;box-shadow:inset 0 0 0 2px var(--halo),0 0 0 2px var(--halo)}.ring2.hover {border-style:dashed;border-color:var(--muted)}.tip {position:fixed;z-index:2147483645;pointer-events:none;max-width:300px;background:#2a2b2d;color:#fff;font-size:14px;font-weight:500;line-height:1.5;border-radius:var(--r12);padding:9px 13px;box-shadow:0 0 0 1px rgba(255,255,255,.18),0 8px 20px rgba(0,0,0,.2)}.tip .chip {background:rgba(255,255,255,.16);color:#fff}.tip::before {content:\"\";position:absolute;left:var(--ax,20px);width:10px;height:10px;background:inherit;transform:rotate(45deg);border-radius:2px}.tip[data-side=below]::before {top:-4px}.tip[data-side=above]::before {bottom:-4px}.tip[data-side=right]::before {left:-4px;top:var(--ay,14px)}.tip[data-side=left]::before {left:auto;right:-4px;top:var(--ay,14px)}.ring.danger + .tip {background:var(--danger)}.dialog {position:fixed;right:24px;bottom:24px;z-index:2147483647;width:min(372px,calc(100vw - 32px));max-height:calc(100vh - 32px);overflow:auto;background:var(--bg);color:var(--text-2);border-radius:var(--r20);box-shadow:0 0 0 2px var(--danger),0 12px 32px rgba(0,0,0,.2);padding:18px 18px 16px;font-size:15px;line-height:1.5;animation:axis-in var(--d2) var(--ease)}.dialog[data-kind=unk] {box-shadow:0 0 0 2px var(--warn-ring),0 12px 32px rgba(0,0,0,.2)}.dialog[data-place=center] {left:50%;right:auto;top:50%;bottom:auto;transform:translate(-50%,-50%);animation:none}.dialog h2 {display:flex;align-items:center;gap:10px;margin:0 0 8px;font-size:18px;font-weight:700;color:var(--text);line-height:1.35}.dialog h2::before {content:\"\";flex:none;width:32px;height:32px;border-radius:50%;background:var(--danger-10) url(\"data:image/svg+xml,%3Csvg xmlns=%27http://www.w3.org/2000/svg%27 viewBox=%270 0 24 24%27 fill=%27none%27 stroke=%27%23c12e39%27 stroke-width=%272.4%27 stroke-linecap=%27round%27%3E%3Cpath d=%27M12 7v6M12 17v.2%27/%3E%3C/svg%3E\") center/18px no-repeat}.dialog[data-kind=unk] h2::before {background-color:var(--warn-10)}.dialog p {margin:0 0 6px;font-size:15px}.dlg-next {padding:8px 12px;border-radius:var(--r12);background:var(--bg-2);font-size:14px!important}.dlg-next b {font-weight:600;color:var(--muted);margin-right:8px}.parts {counter-reset:pt;margin:12px 0 0;display:grid;gap:8px}.parts > li {counter-increment:pt;position:relative;padding:0 0 0 34px}.parts > li::before {content:counter(pt);position:absolute;left:0;top:10px;width:24px;height:24px;border-radius:50%;background:var(--bg-3);color:var(--text-2);font-size:13px;font-weight:700;display:flex;align-items:center;justify-content:center}.dialog label {display:flex;align-items:center;gap:12px;min-height:44px;margin:0;padding:0 14px;border-radius:var(--r12);background:var(--bg-2);font-size:16px;font-weight:600;color:var(--text);cursor:pointer}.dialog label:has(.ack:checked) {background:var(--danger-10)}.dialog .ack {width:20px;height:20px;margin:0;flex:none;accent-color:var(--danger)}.dialog .row {flex-wrap:nowrap}.dialog .show {flex:1;border-radius:var(--r44);background:var(--danger);color:#fff}.dialog .show:hover {background:var(--danger-2)}.dialog .show[disabled],.dialog .show[disabled]:hover {background:var(--bg-3);color:var(--muted)}.dialog .cancel {border-radius:var(--r44)}.small {font-size:13px;color:var(--muted);margin:12px 0 0!important}.sr-live {position:fixed;width:1px;height:1px;margin:-1px;padding:0;border:0;overflow:hidden;clip:rect(0 0 0 0);clip-path:inset(50%);white-space:nowrap}@media (prefers-reduced-motion:reduce) {*,*::before,*::after {transition:none!important;animation:none!important}.ring::after {display:none}}@media (max-width:520px) {.fab {right:16px;bottom:16px}.panel {left:8px;right:8px;width:auto;bottom:84px;max-height:calc(100vh - 100px)}.ask,.panel > .status,.panel > .integrity,.panel > .note,.home,.cands,.preview {margin-left:16px;margin-right:16px}.foot {margin:16px -16px 0;padding:12px 16px 16px}.bar,.dialog {left:8px;right:8px;width:auto}.bar,.bar[data-dock=bl] {bottom:8px;left:8px;right:8px;border-radius:var(--r20)}.bar[data-dock=tr],.bar[data-dock=tl] {top:8px;bottom:auto;left:8px;right:8px;border-radius:var(--r20)}.dialog {bottom:8px}.bar .text {font-size:17px}}";
  root.innerHTML = [
    '<button class="fab" type="button" aria-expanded="false" aria-controls="axis-panel" aria-label="' + esc(t('fabAria')) + '"><svg class="fi" viewBox="4 4 112 112" aria-hidden="true" focusable="false"><g stroke="#262A36" stroke-width="7" fill="none"><line x1="60" y1="20" x2="43.97" y2="55.62"/><line x1="38.23" y1="68.38" x2="28.1" y2="90.88"/><line x1="60" y1="20" x2="76.03" y2="55.62"/><line x1="81.77" y1="68.38" x2="91.9" y2="90.88"/><line x1="48.1" y1="62" x2="71.9" y2="62"/></g><circle cx="24" cy="100" r="10" fill="none" stroke="#262A36" stroke-width="6"/><circle cx="96" cy="100" r="10" fill="none" stroke="#262A36" stroke-width="6"/><circle cx="41.1" cy="62" r="7" fill="none" stroke="#262A36" stroke-width="5"/><circle cx="78.9" cy="62" r="7" fill="none" stroke="#262A36" stroke-width="5"/><circle cx="60" cy="20" r="14" fill="#FF6A33"/></svg></button>',
    '<section class="panel" id="axis-panel" role="dialog" aria-modal="false" aria-labelledby="axis-title" hidden>',
    ' <div class="head"><button type="button" class="ib back" hidden><span class="sr">' + esc(t('toHome')) + '</span></button><h2 id="axis-title">' + esc(t('title')) + '</h2>',
    '  <button type="button" class="ib info" aria-expanded="false" aria-controls="axis-how" aria-label="' + esc(t('howAria')) + '"></button>',
    '  <button type="button" class="ib x" aria-label="' + esc(t('closeAria')) + '"><span class="sr">' + esc(t('close')) + '</span></button></div>',
    ' <form class="ask"><label for="axis-q">' + esc(t('askLabel')) + '</label>',
    '  <div class="pill"><input id="axis-q" type="text" autocomplete="off" placeholder="' + esc(t('askPh')) + '">',
    '  <button type="button" class="voice" aria-pressed="false" title="' + esc(t('voiceSoon')) + '" aria-label="' + esc(t('voiceAria')) + '"></button>',
    '  <button type="submit" class="primary go" aria-label="' + esc(t('find')) + '"><span class="sr">' + esc(t('find')) + '</span></button></div></form>',
    ' <p class="status" role="status" aria-live="polite"></p>',
    ' <p class="note integrity" hidden></p>',
    ' <div class="howpop" id="axis-how" role="tooltip" hidden><h3>' + esc(t('howH')) + '</h3><ul class="how"><li>' + esc(t('how1')) + '</li><li>' + esc(t('how2')) + '</li><li class="d">' + esc(t('how3')) + '</li></ul></div>',
    ' <div class="home">',
    '  <div class="recent" hidden><h3>' + esc(t('recentH')) + '</h3><button type="button" class="again"></button></div></div>',
    ' <div class="cands" hidden><h3>' + esc(t('candsH')) + ' <span class="num n-c"></span></h3><ul class="c"></ul></div>',
    ' <div class="preview" hidden><h3>' + esc(t('previewH')) + ' <span class="num n-s"></span></h3><ol></ol><p class="warn" hidden></p>',
    '  <div class="row foot"><button type="button" class="start primary">' + esc(t('start')) + '</button></div></div>',
    '</section>',
    '<section class="bar" role="region" aria-label="' + esc(t('barAria')) + '" hidden>',
    ' <div class="bar-top"><span class="tier" aria-hidden="true"></span><span class="count"></span>',
    '  <button type="button" class="ib min" aria-label="' + esc(t('minAria')) + '"><span class="sr">' + esc(t('min')) + '</span></button>',
    '  <button type="button" class="stop">' + esc(t('stop')) + '</button></div>',
    ' <div class="prog" aria-hidden="true"><i></i></div>',
    ' <p class="text" tabindex="-1"></p><p class="hint"></p><div class="facts"><p class="next"></p><p class="goal"></p></div><p class="gate" hidden></p>',
    ' <p class="msg" role="status" aria-live="polite"></p><p class="note integrity" hidden></p><div class="extra"></div>',
    '</section>',
    '<div class="ring" aria-hidden="true" hidden></div><div class="tip" hidden></div><div class="ring2" aria-hidden="true" hidden></div>',
    '<div class="dialog" role="alertdialog" aria-modal="false" aria-labelledby="axis-dlg-t" aria-describedby="axis-dlg-d" hidden>',
    ' <h2 id="axis-dlg-t">' + esc(t('dlgTitle')) + '</h2><p id="axis-dlg-d"></p><p class="dlg-next"></p>',
    ' <ol class="parts"><li><label><input type="checkbox" class="ack"> <span class="ack-t">' + esc(t('ack')) + '</span></label></li>',
    ' <li><div class="row"><button type="button" class="show" disabled>' + esc(t('show')) + '</button><button type="button" class="cancel">' + esc(t('cancel')) + '</button></div></li></ol>',
    ' <p class="small">' + esc(t('dlgSmall')) + '</p>',
    '</div>',
    '<p class="sr-live" aria-live="polite" aria-atomic="true"></p>'
  ].join('\n');
  // 스타일: 만든 스타일시트(adoptedStyleSheets)는 CSP style-src 'unsafe-inline' 없이도 적용된다(측정).
  // 안 되는 환경이면 <style>로(엄격한 CSP에서는 모양 없이 동작만 함)
  (function () {
    try {
      var sh = new CSSStyleSheet();
      sh.replaceSync(CSS);
      root.adoptedStyleSheets = [sh];
      if (root.adoptedStyleSheets.length === 1) return;
    } catch (e) { /* 아래로 */ }
    var st = document.createElement('style');
    st.textContent = CSS;
    root.insertBefore(st, root.firstChild);
  })();
  function $(sel) { return root.querySelector(sel); }
  function $$(sel) { return Array.prototype.slice.call(root.querySelectorAll(sel)); }
  function el(tag, attrs, text) {
    var e = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) { e.setAttribute(k, attrs[k]); });
    if (text != null) e.textContent = text;
    return e;
  }

  // ───────────── 안내 중 리스너 (그만하기에서 전부 뗀다) ─────────────
  var L = [], timers = { url: null, raf: null, later: null }, mo = null, hl = { el: null, step: null };
  function on(tg, type, fn, opt) { N.apply(N.listen, tg, [type, fn, opt]); L.push([tg, type, fn, opt]); }
  function offAll() {
    L.forEach(function (x) { N.apply(N.unlisten, x[0], [x[1], x[2], x[3]]); });
    L = [];
    if (mo) { mo.disconnect(); mo = null; }
    endDetour(); hoverStop();
    clearInterval(timers.url); clearTimeout(timers.later); cancelAnimationFrame(timers.raf);
    timers = { url: null, raf: null, later: null };
  }
  function inWidget(e) { return (e.composedPath ? e.composedPath() : []).indexOf(host) >= 0; }

  function attach() {
    if (L.length) return;
    on(document, 'click', onPageClick, true);
    on(document, 'change', onPageInput, true);
    on(document, 'keydown', onPageKey, true);
    on(document, 'pointerover', onPageOver, true);   // 호버 단계: 사용자가 부모에 마우스를 올렸나(isTrusted만)
    on(document, 'focusin', onPageOver, true);
    on(window, 'scroll', place, true);
    on(window, 'resize', function () { place(); placeDialog(); });
    var href = location.href;
    timers.url = setInterval(function () { if (location.href !== href) { href = location.href; check('url'); } }, 400);
    mo = new MutationObserver(function (recs) {
      var relevant = recs.some(function (r) { return r.type === 'attributes' || (hl.el && !hl.el.isConnected); });
      if (relevant) later('dom', 300);
    });
    mo.observe(document.body || document.documentElement, { subtree: true, childList: true, attributes: true,
      attributeFilter: ['aria-expanded', 'aria-selected', 'hidden', 'open', 'aria-hidden'] });
  }
  function later(reason, msDelay) {
    clearTimeout(timers.later);
    timers.later = setTimeout(function () { check(reason); }, msDelay);
  }

  // ───────────── 사용자 행동 감지 (위젯은 누르지 않고 듣기만, isTrusted만) ─────────────
  // 페이지 스크립트가 만든 가짜 클릭/입력(el.click(), dispatchEvent)은 진행으로 안 친다(URL/DOM 변화 감시는 그대로)
  function cur() { return S.step; }
  function isHl(tg) { return hl.el && tg && (tg === hl.el || hl.el.contains(tg)); }
  function markFilled() { var st = cur(); if (st) S.filledNow = { pos: S.pos, action_id: st.action_id }; }
  // 테두리를 누르면 그 클릭이 다른 페이지로 넘어가도 '따라 눌렀음'을 서버에 알리도록 짧게 남긴다(서버 맴돌기 감지가 씀:
  // 지도대로 눌렀는데 같은 화면으로 돌아옴). 다음 check가 보내면 지운다
  var DID_KEY = KEY + ':did', DID_TTL_MS = 10000;
  function onPageClick(e) {
    if (!isTrusted(e) || inWidget(e) || S.phase !== 'guide') return;
    if (dt && dt.layer.contains(e.target)) {   // 창 닫기 우회: 지도 단계를 따른 게 아님(서버 맴돌기 셈에 안 넣음)
      S.lastDid = 'other';
      setTimeout(retarget, 150); later('detour', 350);
      return;
    }
    var step = cur(), followed = isHl(e.target);
    if (followed && S.walkEl && hl.el === S.walkEl) { S.lastDid = 'other'; later('click', 350); return; }   // 다음 쪽 넘기기(지도 단계 아님)
    S.lastDid = followed ? 'followed' : 'other';
    if (followed) store.set(DID_KEY, String(Date.now())).catch(noop);
    if (followed && step && (step.in_place || (!step.dst && S.pos === S.plan.steps.length - 1))) {
      if (!step.dst) return finish('action', null, navTarget(e.target));   // 목표 = 행동 (도착 화면을 지도가 모름): 사용자가 직접 누름
      markFilled();
    }
    later('click', 350);
  }
  function onPageInput(e) {
    var step = cur();
    if (!isTrusted(e) || S.phase !== 'guide' || !step || !isHl(e.target) || (step.kind !== 'type' && step.kind !== 'select')) return;
    if (step.kind === 'select' || (e.target.value || '').trim()) {
      markFilled();
      S.lastDid = 'followed';
      later('input', 100);
    }
  }
  function onPageKey(e) {
    var step = cur();
    if (isTrusted(e) && e.key === 'Escape' && dt) { setTimeout(retarget, 150); setTimeout(retarget, 600); }
    if (isTrusted(e) && e.key === 'Enter' && step && step.kind === 'type' && isHl(e.target) && (e.target.value || '').trim()) {
      markFilled();   // Enter로 폼이 바로 제출되면 다음 페이지에서 서버가 이어 감
      S.lastDid = 'followed';
    }
  }

  // ───────────── 진행 판정 (서버 /session/check가 where + 다음 단계 + 재경로를 정함) ─────────────
  // epoch: 그만하기/끝/새 질문/시작/확인 때 올린다. 그 전에 나간 응답은 도착해도 버린다
  // (안 그러면 그만한 안내가 응답 하나로 되살아남).
  var busy = false, again = null, epoch = 0;
  function bump() { epoch++; busy = false; again = null; }
  function check(reason) {
    if (!S.token || ['guide', 'lost', 'pick', 'confirm'].indexOf(S.phase) < 0) return Promise.resolve();
    if (S.stuck && reason !== 'restart') return Promise.resolve();   // 반복으로 멈춤: 사용자가 고를 때까지 다시 안 그림
    if (busy) { again = again === 'restart' ? again : reason; return Promise.resolve(); }
    busy = true;
    var my = epoch;
    return doCheck(reason, my).catch(function (err) {
      if (my !== epoch) return;
      if (err.status === 401) return expired();
      setTier('red', t('noServer', err.message));
      render();
    }).then(function () {
      if (my !== epoch) return;
      busy = false;
      if (again) { var r = again; again = null; return check(r); }
    });
  }
  function doCheck(reason, my) {
    var t0 = performance.now(), sn = snap(), step = cur();   // step = 확인 전 단계(drift 같은 훅이 씀)
    showIntegrity(sn.obs.integrity);
    var body = { snapshot: brief(sn.obs), reason: reason, did: S.lastDid || 'none', filled: S.filledNow,
      restart: reason === 'restart' };
    if (S.live && step && step.target_check && S.target) body.fp = fingerprint(step);   // (design-v2 2단계) 확인한 대상이 바뀌었나
    if (S.formPos) body.form = formNames();   // (design-v2 2단계 form_pos) 한 URL 다단계 폼의 지금 단계(보이는 칸 이름, 값 아님)
    if (body.did !== 'none') store.remove(DID_KEY).catch(noop);
    var tw = performance.now();
    return sapi('/check', body).then(function (v) {
      if (my !== epoch) return;
      var locMs = performance.now() - tw, w = v.where, did = S.lastDid || 'none', d = v.decision;
      S.lastDid = null; S.filledNow = null;
      apply(v);
      var ev = { expected_state: v.expected_state, observed_state: w.state_id, observed_skeleton: sn.obs.signature.skeleton_hash,
        locate_verdict: w.verdict, locate_score: w.score, tier: w.tier, user_did: did, outcome: 'ok' };
      var note = { plan_step: S.pos, n_steps: S.plan ? S.plan.steps.length : 0, reason: reason, decision: d };
      var lat = { capture_ms: sn.ms, locate_ms: locMs };
      if (d === 'goal') return finish('state', evBody(ev, lat, t0, note, 'goal_reached'));
      if (d === 'lost' || d === 'noroute' || d === 'restart_noroute' || d === 'loop') {
        clearHl();
        S.phase = 'lost';
        setTier('red', d === 'noroute' ? t('noRoute') : d === 'restart_noroute' ? t('restartNoRoute') : d === 'loop' ? t('loop')
          : w.verdict === 'none' ? t('lostNone') : t('lostDiff'));
        post(ev, lat, t0, note, 'fallback');
        render(); if (d !== 'loop') drift('unexpected_state', sn, step, w);
        return;
      }
      if (d === 'replan' || d === 'restart') {
        setTier(w.tier, d === 'replan' ? t('replanned') : t('restarted'));
        ev.action_id = S.plan.steps[0] && S.plan.steps[0].action_id;
        post(ev, lat, t0, note, 'replan'); if (d === 'replan') drift('replan_loop', sn, step, w);
        return showStep(sn, ev, lat, t0, note, true);
      }
      if (['stay', 'advance', 'back'].indexOf(d) < 0) { render(); return; }   // preview/done: 할 일 없음
      setTier(w.tier, d === 'back' ? t('back') : w.tier === 'green' ? t('onTrack') : t('looksDiff'));
      return showStep(sn, ev, lat, t0, note, false);
    });
  }

  // 현재 단계 표시: 확인 전(서버가 locator를 안 줌)이면 확인 창, 슬롯이면 항목 고르기, 아니면 요소 찾아 테두리
  function showStep(sn, ev, lat, t0, note, alreadyLogged) {
    var step = cur();
    note.plan_step = S.pos;
    if (!step) {
      return finish('state', alreadyLogged ? null : evBody(ev, lat, t0, note, 'ok'));
    }
    ev.action_id = step.action_id;
    S.walkEl = null;
    if (S.live && step.bind && !S.picked[step.idx] && !S.linkPick[step.idx]) {   // (design-v2 2단계) 항목 단계: live 줄 묶기
      var bk = S.bindRes[bindKey(step)], bi = bindItems(step, sn);
      if (!bk && bi.length) return liveBind(sn, step, bi, ev, lat, t0, note, alreadyLogged);
      if (bk && bk.r.status !== 'asking') { var ab = applyBind(sn, step, bi, ev, lat, t0, note, alreadyLogged); if (ab !== null) return ab; }
      if (!bk && !bi.length) S.bindRes[bindKey(step)] = { r: { status: 'empty' } };
    }
    if (S.live && S.phase === 'confirm' && step.target_check && !S.target && !(step.bind === 'slot' && !S.picked[step.idx])) {
      var tk = S.bindRes['t:' + bindKey(step)];
      if (!tk || tk.r.status !== 'asking') return liveTarget(sn, step, ev, lat, t0, note, alreadyLogged);
    }
    if (S.phase === 'confirm') {
      clearHl();
      // 되돌릴 수 없는 묶음 슬롯 단계(행마다 'Renew'): 어느 항목인지 먼저 고르고, 확인 창에 그 항목을 보여 준 뒤 테두리
      // (예전에는 확인 창 -> 항목 고르기 순서라 확인 창이 '목록에서 원하는 항목을 고르세요'만 보여 줬다, docs/graph-select.md §안전)
      if (S.slotList && !S.picked[step.idx] && !liveOwns(step)) {
        var its = slotItems(S.slotList, sn.obs, sn.nodes);
        // 묶음 css에 맞는 항목이 화면에 없으면(닫힌 메뉴, 안 그려진 목록) slotItems가 물러난 다른 요소를 고르게 하지 않는다:
        // 확인 창은 그대로 두고, 확인 뒤 예전 길(메뉴 다시 열기 / 고르기)로 감(리뷰 2026-11-07)
        if (its.length && inSlotCss(its, S.slotList, sn.nodes)) {
          var h1 = step.slot_hint && its.filter(function (e) { return e.label.trim() === step.slot_hint; });
          if (h1 && h1.length === 1 && !S.live) {
            S.picked[step.idx] = h1[0].label;
            sapi('/pick', { pos: S.pos, action_id: step.action_id, name: h1[0].label }).catch(noop);
          } else { S.phase = 'pick'; S.pickConfirm = true; S.pickItems = its.map(function (e) { return e.label; }).slice(0, 50); pickEls = its.map(function (e) { return sn.nodes[e.i]; }); }
        }
      }
      render();
      if (!alreadyLogged) post(ev, lat, t0, note, 'ok');
      return;
    }
    S.pickConfirm = false;
    var tg = performance.now();
    if (step.locator && step.locator.name_match === 'slot' && !S.picked[step.idx]) {
      var items = slotItems(step.locator, sn.obs, sn.nodes);
      var hint = step.slot_hint && items.filter(function (e) { return e.label.trim() === step.slot_hint; });
      // 힌트와 정확히 같은 이름 하나면 그걸로. live 묶기가 맡은 단계(묶기 결과가 고르기/없음)에서는 시스템이 고르지 않는다
      if (hint && hint.length === 1 && !liveOwns(step)) S.picked[step.idx] = hint[0].label;
      else if (!inSlotCss(items, step.locator, sn.nodes) && canReopen(step)) {
        // 호버 메뉴 안 묶음인데 메뉴가 닫힘(묶음 css에 맞는 보이는 항목 없음 = slotItems가 바깥 링크로 물러난 것): 부모에 다시 올리라고
        reopen(step); render();
        if (!alreadyLogged) post(ev, lat, t0, note, 'ok');
        return;
      } else {
        clearHl(); S.phase = 'pick'; S.pickItems = items.map(function (e) { return e.label; }).slice(0, 50); pickEls = items.map(function (e) { return sn.nodes[e.i]; });
        render();
        if (!alreadyLogged) post(ev, lat, t0, note, 'ok');
        return;
      }
    }
    var g = ground(step, sn.obs, sn.nodes);
    lat.ground_ms = performance.now() - tg;
    if (g.el && g.el === hl.el && S.phase === 'guide' && note.reason === 'dom') { place(); return; }   // 바뀐 것 없음
    ev.ground_result = g.result; ev.ground_via = g.via;
    S.phase = 'guide';
    if (g.el && repeatHit(step, note.reason, ev.user_did)) return repeatStop(ev, lat, t0, note, alreadyLogged);
    if ((!g.el || !shown(g.el)) && canReopen(step)) {   // 호버 메뉴 안 단계인데 메뉴가 닫혀 있음: 부모에 다시 올리라고
      reopen(step); render();
      if (!alreadyLogged) post(ev, lat, t0, note, 'ok');
      return;
    }
    if (!g.el) {
      clearHl();
      setTier('red', t('miss'));
      ev.tier = 'red'; drift('locator_miss', sn, step);
    } else highlight(g.el, step);
    render();
    if (!alreadyLogged) post(ev, lat, t0, note, 'ok');
  }

  function evBody(ev, lat, t0, note, outcome) {
    ev.outcome = outcome;
    lat.total_ms = performance.now() - t0;
    ev.latency = {};
    Object.keys(lat).forEach(function (k) { ev.latency[k] = Math.round(lat[k] * 100) / 100; });
    return { step: ev, note: note };
  }
  function post(ev, lat, t0, note, outcome) {
    if (!S.token) return;
    sapi('/event', evBody(ev, lat, t0, note, outcome)).catch(noop);
  }
  // 세션 끝: 마지막 기록을 같이 보내서(순서 보장) 서버가 기록하고 세션을 지운다
  function end(event) {
    if (S.token) sapi('/end', { event: event || null }).catch(noop);
    S.token = null;
    forget();
  }

  // drift 텔레메트리 + 런타임 검증 폴백(R3, docs/pipeline.md). 둘 다 세션 토큰으로 보내고, site/버전/세션은 서버가 정한다.
  // ID/판정만 보내고 질의는 안 보낸다. locator_miss면 /verify에 후보 요소(이름은 숫자 마스킹, 랜드마크는 role만,
  // href는 경로+쿼리(긴 값은 *))를 주고, 서버가 비슷한 요소를 고르면 노란 테두리. 같은 경로 판·단계는 한 번만 묻되,
  // 칠하기 직전에 지금 화면에서 그 요소의 이름/role이 서버가 본 것과 같은지 다시 본다. 비가역/위험/슬롯/확인 전은 서버가 안 줌.
  var driftSeen = {};
  function hrefOf(e) {
    try {
      var u = new URL(e.href);
      return G.axisObserve.mask(u.pathname + u.search.replace(/=([^&]{25,})/g, '=*')).slice(0, 300);
    } catch (x) { return null; }
  }
  function drift(kind, sn, step, w) {
    var tok = S.token, sid = S.sid, my = epoch, rev = S.rev, pos = S.pos;
    if (!tok || (kind === 'locator_miss' && !(step && step.locator))) return;   // navigate 단계는 요소가 없음
    var ev = { kind: kind, state_id: step ? step.src : null, action_id: step ? step.action_id : null };
    function report(x) { api('/telemetry/drift', Object.assign({ token: tok }, ev, x)).catch(noop); }
    if (kind === 'replan_loop') {   // 서버가 경로 판(rev) ≥ 3일 때만 받는다(페이지마다 S가 새로 시작해서 rev로 셈)
      if (rev >= 3 && !driftSeen['loop|' + sid]) { driftSeen['loop|' + sid] = 1; report({}); }
      return;
    }
    if (kind !== 'locator_miss') return report({ verdict: w.verdict, score: w.score });
    var key = sid + '|' + rev + '|' + pos + '|' + step.action_id, p = driftSeen[key];
    if (!p) {
      var fp = (step.locator.frame_path || []).join('>'), mask = G.axisObserve.mask;
      var els = sn.obs.elements.filter(function (e) {   // 서버가 보는 후보만(본문 256 KiB 한도 안에)
        return e && e.name && e.vis.visible !== false && e.vis.ax_included && e.frame_path.join('>') === fp;
      }).slice(0, 800).map(function (e) {
        return { i: e.i, role: e.role, name: mask(e.name).slice(0, 200), region: e.region, href: e.href ? hrefOf(e) : null,
          within: (e.within || []).map(function (l) { return { role: l.role }; }),
          vis: { visible: e.vis.visible, ax_included: e.vis.ax_included }, frame_path: e.frame_path };
      });
      p = driftSeen[key] = api('/verify', { token: tok, action_id: step.action_id, elements: els })
        .then(function (v) {   // 요소 번호는 이 스냅샷 기준이라 그 스냅샷의 노드 + 서버가 본 이름/role을 돌려준다
          report({ verdict: v.verdict, recovered: v.verdict === 'alternative' });
          if (v.verdict !== 'alternative' || !v.version_match) return null;
          return { node: sn.nodes[v.element.i], name: v.element.name, role: v.element.role };
        }, function () { report({ verdict: 'lost', recovered: false }); return null; });
    }
    p.then(function (r) {   // 그사이 세션/경로 판/단계/phase가 바뀌었거나 진짜 요소를 찾았으면 버림
      if (!r || !r.node || !r.node.isConnected || S.sid !== sid || epoch !== my || S.rev !== rev || S.pos !== pos ||
          S.phase !== 'guide' || hl.el || !S.step || S.step.action_id !== step.action_id) return;
      var now = snap(), e = now.obs.elements.filter(function (x) { return x && now.nodes[x.i] === r.node; })[0];
      if (!e || (e.role || null) !== (r.role || null) || G.axisObserve.mask(e.name || '').slice(0, 200) !== r.name) {
        delete driftSeen[key];   // 요소가 바뀌었음(같은 노드에 다른 이름 등): 다음 검사에서 다시 묻는다
        return;
      }
      highlight(r.node, S.step);
      setTier('yellow', t('similar'));
      render();
    });
  }

  var DONE_KEY = KEY + ':done', DONE_TTL_MS = 15000;
  // 누른 요소가 페이지를 옮기면 그 주소(경로만): 링크 href, 제출 버튼이면 폼 action. fetch만 하는 버튼은 null
  function navTarget(tg) {
    try {
      var a = tg.closest('a[href]'), b = !a && tg.closest('button,input[type=submit]');
      var to = a ? a.href : (b && b.form && b.type === 'submit') ? b.form.action : null;
      return to ? new URL(to, location.href).pathname : null;
    } catch (x) { return null; }
  }
  function finish(how, event, navTo) {
    bump();
    clearHl();
    var step = cur();
    S.phase = 'done';
    setTier('green', how === 'action' ? t('doneAction') : t('doneState'));
    if (how === 'action' && step) {
      event = evBody({ action_id: step.action_id, user_did: 'followed', locate_verdict: 'none', tier: 'green' }, {}, performance.now(),
        { plan_step: S.pos, n_steps: S.plan.steps.length, reason: 'click', decision: 'goal_action_clicked' }, 'goal_reached');
      // 마지막 단계가 링크/제출이면 바로 다음 페이지로 넘어가서 이 '안내 끝' 막대가 사라지고 새 페이지 위젯은 닫힌 채로 뜬다
      // (토큰은 end()가 지움). 그 도착 경로에서만 끝 막대를 이어 보여 주도록 짧게 사는 표시를 남긴다(시각 + 경로, 15초)
      if (navTo) store.set(DONE_KEY, Date.now() + ' ' + navTo).catch(noop);
    }
    repReset();
    end(event);
    offAll();
    render();
  }

  function stop(byUser, event) {
    if (!event && byUser && S.plan && S.token) {
      var step = cur();
      event = evBody({ action_id: step && step.action_id, user_did: 'reject', locate_verdict: 'none' }, {}, performance.now(),
        { plan_step: S.pos, reason: 'stop', decision: 'stop' }, 'abort');
    }
    end(event);
    bump();
    offAll();
    clearHl();
    repReset();
    var q = S.query;
    S = fresh();
    S.query = q; S.lastQuery = q;
    render();
    $('.fab').focus();
  }
  function expired() {   // 서버가 세션을 모름(만료/재시작/위조 토큰): 조용히 접고 다시 묻게
    S.token = null;
    stop(false);
    S.phase = 'panel';
    render();
    setStatus(t('expired'));
  }

  // ───────────── 하이라이트 ─────────────
  // 단계 대상 테두리. v2: 그리기 전에 대상 가운데를 관측기 규칙으로 hit-test해서 창/배너가 가리면 '먼저 창을 닫으세요' 우회,
  // 호버 단계면 부모(점선) + 펼쳐질 자식, 호버 메뉴 안 단계면 부모를 둘째 테두리(점선)로 같이
  function highlight(target, step) {
    var same = hl.el === target || (dt && dt.target === target);
    if (!same) {
      endDetour();
      try { target.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' }); } catch (e) { /* old browsers */ }
    }
    var occ = occluder(target);
    if (occ && !isDialog(occ.layer) && !same) occ = scrollClear(target);   // 화면에 붙은 막대/메뉴: 먼저 가리지 않는 자리로 옮겨 봄
    // 창(dialog류)이거나, 동의 창이거나, 닫기 버튼이 있으면 우회. 닫을 것 없는 고정 메뉴(건국대 오른쪽 퀵메뉴 등)는 Esc 안내가 틀리므로
    // 테두리를 그대로 그리고 '일부 가려져 있어요'만 알린다
    if (occ && (isDialog(occ.layer) || isConsent(occ.layer) || findClose(occ.layer, isConsent(occ.layer)))) return startDetour(target, step, occ);
    endDetour();
    drawRing(target, step, tipFor(target, step), step.kind === 'hover' ? 'hover' : step.irreversible === 'yes' ? 'danger' : '');
    hl.target = target;   // 단계 대상 테두리(우회/다시 열기 테두리 아님): 나중에 창이 떠서 가리면 다시 잰다(recheckCover)
    if (occ) { setTier('yellow', t('fixedCover')); host.setAttribute('data-covered', '1'); } else host.removeAttribute('data-covered');
    if (step.kind === 'hover') hoverWatch('parent', step, target);
    else if (canReopen(step) && parentFor() !== target) { drawRing2(parentFor(), 'hover'); hoverWatch('child', step, target); }
    else hoverStop();
  }
  function tipFor(el, step) {
    var tip = step.kind === 'hover' ? hoverTipText(step, el) : step.text;
    if (step.kind === 'type' && step.slot) tip += step.slot.placeholder ? t('tipPh', step.slot.placeholder) : '';
    if (step.kind === 'select' && step.slot && step.slot.options) tip += t('tipOpts', step.slot.options.slice(0, 6).join(', '));
    var un = unnamedPlace(el, step);
    return un ? tip + t('placeTip', un) : tip;
  }
  function drawRing(el, step, tip, cls) {
    var isNew = hl.el !== el, ring = $('.ring');
    hl.el = el; hl.step = step; hl.target = null;
    ring.className = 'ring' + (cls ? ' ' + cls : '');
    if (isNew) { void ring.offsetWidth; ring.classList.add('arrive'); } else if (ringArrived) ring.classList.add('arrive');
    ringArrived = true;
    rich($('.tip'), tip);
    $('.ring').hidden = false; $('.tip').hidden = false;
    lastRect = '';
    place();
    if (S.lat.t_start && !S.lat.highlight_ms) {
      S.lat.highlight_ms = Math.round((performance.now() - S.lat.t_start) * 10) / 10;
      S.lat.first_highlight_ms = Math.round((S.lat.preview_ms + S.lat.highlight_ms) * 10) / 10;
    }
    loop();
  }
  var ringArrived = false;   // 같은 대상을 다시 그릴 때 className을 바꿔도 모이는 움직임을 다시 틀지 않게(arrive 유지)
  function clearRing() {
    hl.el = null; hl.step = null; ringArrived = false;
    host.removeAttribute('data-covered');
    $('.ring').hidden = true; $('.tip').hidden = true;
    cancelAnimationFrame(timers.raf);
  }
  function clearHl() { clearRing(); endDetour(); hoverStop(); }
  // 코치 카드가 테두리와 겹치면 다른 모서리로: 아래 오른쪽 → 아래 왼쪽 → 위 오른쪽 → 위 왼쪽, 다 겹치면 가장 덜 겹치는 곳.
  // 좁은 화면(카드가 전체 폭)은 아래/위만. 카드가 대상을 가리면 사용자 클릭이 위젯에 떨어진다
  // 카드를 접은 동안 런처(오른쪽 아래)가 테두리 대상과 겹치면 왼쪽 아래로 옮긴다(런처가 사용자 클릭을 가로채지 않게)
  function fabDodge(r) {
    if (!S.min) { host.removeAttribute('data-fabside'); return; }
    var W = vw(), gap = 12, s = 56, m = W <= 520 ? 16 : 24, x = W - m - s, y = innerHeight - m - s;
    var hit = r.right + gap > x && r.left - gap < x + s && r.bottom + gap > y && r.top - gap < y + s;
    if (hit) host.setAttribute('data-fabside', 'left'); else host.removeAttribute('data-fabside');
  }
  function vw() { return document.documentElement.clientWidth || innerWidth; }   // fixed 위치의 기준 폭(스크롤 막대 뺌)
  function dockBar(r) {
    var bar = $('.bar');
    if (bar.hidden) return fabDodge(r);
    var W = vw(), narrow = W <= 520, m = narrow ? 8 : 24, gap = 12, h = bar.offsetHeight, w = bar.offsetWidth;
    var spots = narrow ? [['br', W - m - w, innerHeight - m - h], ['tr', W - m - w, m]]
      : [['br', W - m - w, innerHeight - m - h], ['bl', m, innerHeight - m - h], ['tr', W - m - w, m], ['tl', m, m]];
    var want = null, least = 1e12;
    spots.forEach(function (sp) {
      var ox = Math.max(0, Math.min(sp[1] + w, r.right + gap) - Math.max(sp[1], r.left - gap));
      var oy = Math.max(0, Math.min(sp[2] + h, r.bottom + gap) - Math.max(sp[2], r.top - gap));
      var a = ox * oy;
      if (a < least) { least = a; want = sp[0]; }
    });
    if ((bar.getAttribute('data-dock') || 'br') !== want) bar.setAttribute('data-dock', want);
  }
  var lastRect = '';
  function place() {
    if (!hl.el) return;
    if (!hl.el.isConnected) { clearHl(); later('dom', 50); return; }
    var r = hl.el.getBoundingClientRect(), ring = $('.ring'), tip = $('.tip');
    dockBar(r);
    var key = [r.left, r.top, r.width, r.height].join(',');
    // 같은 자리여도 render()가 data-hl-rect를 지웠으면 다시 씀(항목 고르기 뒤 같은 요소로 돌아오면 테두리는 그려졌는데
    // data-hl-rect만 없어서 하네스가 기다리다 timeout, fresh S0 8개)
    if (key === lastRect && !ring.hidden && host.hasAttribute('data-hl-rect')) return;
    lastRect = key;
    var pad = 6;   // 테두리는 요소 바깥에 (요소를 가리지 않음)
    ring.style.left = (r.left - pad) + 'px'; ring.style.top = (r.top - pad) + 'px';
    ring.style.width = (r.width + 2 * pad) + 'px'; ring.style.height = (r.height + 2 * pad) + 'px';
    host.setAttribute('data-hl-rect', [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)].join(','));
    // 테두리 모서리를 대상 모서리에 맞춤(대상 반경 + 여백), 알약 모양 대상이면 반원까지
    var br = 0;
    try { br = parseFloat(getComputedStyle(hl.el).borderTopLeftRadius) || 0; } catch (e) { br = 0; }
    ring.style.borderRadius = Math.max(8, Math.min(br + pad, (r.height + 2 * pad) / 2)) + 'px';
    placeTip(r, pad, tip);
  }
  var absentEls = null;   // (design-v2 2단계) '목록에 없어요'에서 직접 고르기로 열 때 쓸 줄 요소
  var pickEls = null;   // 항목 고르기 목록 요소(카드 자리 정할 때만, 상태 S에는 안 넣음: state()가 JSON으로 내보냄)
  function unionRect(els) {
    var r = null;
    (els || []).forEach(function (e) {
      if (!e || !e.isConnected) return;
      var b = e.getBoundingClientRect();
      if (!b.width || !b.height || b.bottom < 0 || b.top > innerHeight) return;
      r = r ? { left: Math.min(r.left, b.left), top: Math.min(r.top, b.top), right: Math.max(r.right, b.right), bottom: Math.max(r.bottom, b.bottom) }
        : { left: b.left, top: b.top, right: b.right, bottom: b.bottom };
    });
    return r;
  }
  // 말풍선 자리: 아래/위/오른쪽/왼쪽 중 페이지의 제목·버튼·입력·링크를 가장 덜 가리는 곳(같으면 이 순서). 대상 자신은 절대 안 가림.
  // 호버 메뉴 안 단계는 아래 형제 항목을 가리기 쉬워서 오른쪽을 먼저 본다(docs/demo.md §10 9번)
  var TIP_HIT = 'h1,h2,h3,h4,a[href],button,input,select,textarea,label,[role=button],[role=link],[role=tab],[role=menuitem]';
  function placeTip(r, pad, tip) {
    var w = tip.offsetWidth, h = tip.offsetHeight, g = 12, vw = innerWidth, vh = innerHeight;
    var clampX = function (x) { return Math.max(8, Math.min(x, vw - w - 8)); }, clampY = function (y) { return Math.max(8, Math.min(y, vh - h - 8)); };
    var xs = [r.left - pad, r.left + r.width / 2 - 24, r.right - 24].map(clampX);   // 아래/위는 꼬리가 대상에 닿는 가로 자리 세 가지
    var yb = r.bottom + pad + g, ya = r.top - pad - g - h, ym = clampY(r.top + r.height / 2 - h / 2);
    var cand = [];
    xs.forEach(function (x, k) { cand.push({ side: 'below', x: x, y: yb, ok: yb + h <= vh - 8, rank: k }); });
    xs.forEach(function (x, k) { cand.push({ side: 'above', x: x, y: ya, ok: ya >= 8, rank: 3 + k }); });
    cand.push({ side: 'right', x: r.right + pad + g, y: ym, ok: r.right + pad + g + w <= vw - 8, rank: 6 });
    cand.push({ side: 'left', x: r.left - pad - g - w, y: ym, ok: r.left - pad - g - w >= 8, rank: 7 });
    var child = host.getAttribute('data-hover') === 'child';
    var best = null, bestScore = 1e9;
    cand.forEach(function (c) {
      if (!c.ok) return;
      var sc = tipCost(c.x, c.y, w, h) * 10 + (child && c.side === 'right' ? -1 : c.rank * 0.1);
      if (sc < bestScore) { bestScore = sc; best = c; }
    });
    var c = best || { side: 'below', x: xs[0], y: clampY(yb) };
    tip.style.left = c.x + 'px'; tip.style.top = c.y + 'px';
    var best2 = c.side;
    tip.setAttribute('data-side', best2);   // 꼬리 방향
    if (best2 === 'below' || best2 === 'above') tip.style.setProperty('--ax', Math.max(12, Math.min(r.left + Math.min(r.width / 2, 28) - c.x - 5, w - 22)) + 'px');
    else tip.style.setProperty('--ay', Math.max(10, Math.min(r.top + r.height / 2 - c.y - 5, h - 20)) + 'px');
  }
  function onText(e, px, py) {   // 제목 상자는 줄 전체 폭이라, 실제 글자 줄 사각형 안일 때만
    try {
      var rg = document.createRange(); rg.selectNodeContents(e);
      var rs = rg.getClientRects();
      for (var k = 0; k < rs.length; k++) if (px >= rs[k].left - 4 && px <= rs[k].right + 4 && py >= rs[k].top - 2 && py <= rs[k].bottom + 2) return true;
    } catch (x) { return true; }
    return false;
  }
  function tipCost(x, y, w, h) {   // 말풍선 자리 3x3 점 아래에 있는 페이지의 '중요한' 요소 수. 대상(또는 그 안)이면 크게
    var n = 0;
    for (var i = 0; i < 3; i++) for (var j = 0; j < 3; j++) {
      var e = document.elementFromPoint(x + w * (i + 0.5) / 3, y + h * (j + 0.5) / 3);
      if (!e) continue;
      if (e === host) { n += 3; continue; }   // 카드·런처 아래: 말풍선이 그 뒤에 가려 안 보임
      if (hl.el && (hl.el === e || hl.el.contains(e))) { n += 5; continue; }
      var hit = null;
      try { hit = e.closest(TIP_HIT); } catch (x2) { hit = null; }
      if (hit && (!/^(H[1-4]|LABEL)$/.test(hit.tagName) || onText(hit, x + w * (i + 0.5) / 3, y + h * (j + 0.5) / 3))) n++;
    }
    return n;
  }
  function loop() {
    cancelAnimationFrame(timers.raf);
    (function tick() { place(); placeRing2(); recheckCover(); if (hl.el) timers.raf = requestAnimationFrame(tick); })();
  }
  // 테두리를 그린 뒤에 뜬 창(타이머로 뜨는 설문, data.go.kr 실측)도 잡는다: 0.3초마다 대상 가운데를 다시 hit-test
  var lastCover = 0;
  function recheckCover() {
    if (!hl.el || hl.target !== hl.el || dt || S.phase !== 'guide' || host.getAttribute('data-covered') === '1') return;
    var now = Date.now();
    if (now - lastCover < 300) return;
    lastCover = now;
    if (occluder(hl.el)) { highlight(hl.el, hl.step); render(); }
  }

  // ───────────── v2: 가림 인식 → '먼저 창을 닫으세요' 우회 (docs/widget-v2.md §1) ─────────────
  // 위젯은 여기서도 아무것도 대신 누르지 않는다. 닫기 버튼에 테두리만 그리고, 동의/수락/거부 같은 '고르기'는 절대 가리키지 않는다.
  var CLOSE_NAME = /^(?:[x×✕✖╳]|close|close (?:this )?(?:dialog|window|popup|pop-up|banner|modal|survey|message|notice)|dismiss|hide|닫기|닫음|창\s*닫기|팝업\s*닫기|레이어\s*닫기|설문\s*닫기|no,?\s*thanks|not now|maybe later|나중에(?:\s*하기)?|다음에(?:\s*하기)?)$/i;
  var LATER = /^(?:no,?\s*thanks|not now|maybe later|나중에(?:\s*하기)?|다음에(?:\s*하기)?)$/i;   // 동의 창에서는 이것도 '고르기'(거절)라 안 가리킴
  var CLOSE_WORD = /\b(?:close|dismiss)\b|닫기/i;
  var CLOSE_ATTR = /(?:^|[\s_-])(?:close|dismiss)(?:$|[\s_-])|btn-?close|close-?btn/i;
  var CHOICE = /accept|agree|allow|consent|approve|reject|decline|refuse|deny|opt[\s-]?(?:in|out)|\bok\b|okay|got it|continue|submit|save|settings|preferences|customi[sz]e|manage|동의|수락|허용|거부|거절|확인|저장|설정|선택|계속/i;
  var CONSENT = /cookie|consent|gdpr|ccpa|privacy|쿠키|개인정보|동의/i;
  var dt = null, dtMo = null, dtTimer = null;   // 지금 우회 {kind: close|escape|choose, target, step, layer, close}
  function shown(e) {
    if (!e || !e.isConnected) return false;
    var r = e.getBoundingClientRect();
    if (!r.width || !r.height) return false;
    try { if (e.checkVisibility && !e.checkVisibility({ visibilityProperty: true, opacityProperty: true })) return false; } catch (x) { /* old */ }
    return true;
  }
  function nameOf(e) { try { return (G.axisObserve.inspect(e).name || '').trim(); } catch (x) { return ''; } }
  // 대상 가운데가 창/배너(dialog류, position fixed/sticky)에 가려졌나. 위젯 자기 막대에 걸린 건 셈하지 않음(dockBar가 옮김)
  function occluder(target) {
    var ht = G.axisObserve && G.axisObserve.hitTest, r;
    if (!ht || !target || !target.isConnected) return null;
    try { r = ht(target); } catch (e) { return null; }
    if (!r.measured || !r.covered || !r.layer || r.hit === host || r.layer === host || r.layer.contains(target)) return null;
    return r;
  }
  function isDialog(layer) {
    try { return layer.matches('dialog,[role=dialog],[role=alertdialog],[aria-modal=true],[popover]'); } catch (e) { return false; }
  }
  function scrollClear(target) {   // 가운데가 가리면 위/아래 끝 자리도 재 봄. 다 가리면 가운데로 되돌림
    var blocks = ['start', 'end'];
    for (var i = 0; i < blocks.length; i++) {
      try { target.scrollIntoView({ block: blocks[i], inline: 'nearest', behavior: 'instant' }); } catch (e) { return occluder(target); }
      if (!occluder(target)) return null;
    }
    try { target.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' }); } catch (e) { /* old */ }
    return occluder(target);
  }
  function isConsent(layer) {
    return CONSENT.test([layer.id, layer.getAttribute('class'), layer.getAttribute('aria-label'), (layer.textContent || '').slice(0, 600)].join(' '));
  }
  // 결정적 닫기 찾기: 이름이 닫기류(3) > 이름에 닫기 말(2) > 이름 없는데 class/id/aria-label/title/data-dismiss가 닫기(1). 같으면 DOM 순서
  function findClose(layer, consent) {
    var best = null, top = 0;
    Array.prototype.forEach.call(layer.querySelectorAll('button,[role=button],a[href],input[type=button],input[type=image],[data-dismiss],[data-bs-dismiss]'), function (e) {
      if (!shown(e)) return;
      var nm = nameOf(e);
      if (CHOICE.test(nm) || (consent && LATER.test(nm))) return;
      var attrs = [e.id, e.getAttribute('class'), e.getAttribute('aria-label'), e.getAttribute('title')].join(' ');
      var sc = CLOSE_NAME.test(nm) ? 3 : CLOSE_WORD.test(nm) ? 2
        : (!nm && (e.hasAttribute('data-dismiss') || e.hasAttribute('data-bs-dismiss') || CLOSE_ATTR.test(attrs))) ? 1 : 0;
      if (sc > top) { best = e; top = sc; }
    });
    return best;
  }
  function startDetour(target, step, occ) {
    var layer = occ.layer, consent = isConsent(layer), close = findClose(layer, consent);
    dt = { kind: close ? 'close' : consent ? 'choose' : 'escape', target: target, step: step, layer: layer, close: close, consent: consent };
    host.setAttribute('data-detour', dt.kind);
    hoverStop();
    setTier('yellow', dt.kind === 'close' ? t('detourThen', step.text) : dt.kind === 'choose' ? t('detourConsent') : t('detourEsc'));
    if (close) {
      var nm = nameOf(close);
      drawRing(close, step, (nm && !/^[x×✕✖╳]$/i.test(nm) ? t('detourTip', nm) : t('detourTipX', unnamedPlace(close, null, true))) +
        (consent ? '' : t('escHint')), 'detour');
    } else clearRing();
    if (!dtMo) {   // 창이 사라지면(지워짐/숨김/닫힘) 원래 단계로
      dtMo = new MutationObserver(function () { clearTimeout(dtTimer); dtTimer = setTimeout(retarget, 120); });
      dtMo.observe(document.documentElement, { subtree: true, childList: true, attributes: true,
        attributeFilter: ['class', 'style', 'hidden', 'open', 'aria-hidden', 'aria-modal'] });
    }
  }
  function endDetour() {
    if (dtMo) { dtMo.disconnect(); dtMo = null; }
    clearTimeout(dtTimer);
    dt = null;
    host.removeAttribute('data-detour');
  }
  function retarget() {
    var d = dt;
    if (!d || S.phase !== 'guide') return;
    if (!d.target.isConnected) { clearHl(); later('dom', 50); return; }
    var occ = occluder(d.target);
    if (occ && occ.layer === d.layer && (!d.close || shown(d.close))) return;   // 그대로 가려짐
    repReset();                       // 창을 닫음 = 앞으로 감(반복으로 안 셈)
    setTier('green', '');
    highlight(d.target, d.step);      // 다른 창이 또 가리면 새 우회, 아니면 원래 단계 테두리
    render();
  }

  // ───────────── v2: 이름 없는 대상 설명 (보이는 위치/영역/아이콘만, 이름은 절대 지어내지 않음) ─────────────
  function unnamedPlace(el, step, force) {
    var loc = step && step.locator;
    if (!force && (!loc || loc.name || loc.name_match === 'slot')) return null;
    var r = el.getBoundingClientRect(), L = STR[LANG];
    var v = r.top + r.height / 2 < innerHeight / 3 ? 0 : r.top + r.height / 2 > innerHeight * 2 / 3 ? 2 : 1;
    var h = r.left + r.width / 2 < innerWidth / 3 ? 0 : r.left + r.width / 2 > innerWidth * 2 / 3 ? 2 : 1;
    var regs = ((loc && loc.within) || []).map(function (w) { return L.region[w.role]; }).filter(Boolean);
    var icon = !(el.textContent || '').trim() && el.querySelector && el.querySelector('svg,img,i,[class*=icon]');
    return t('placeScreen', L.pos[v][h]) + (regs.length ? t('placeIn', regs[regs.length - 1]) : '') + (icon ? t('placeIcon') : '');
  }

  // ───────────── v2: 관문(gate=auth|apply|pay) 안내: 모달 아님, 단계 옆 한 줄 (진짜 커밋은 기존 확인 창 그대로) ─────────────
  function gateNotice(step) {
    if (!step || !step.gate || step.confirm || ['auth', 'apply', 'pay'].indexOf(step.gate) < 0) return null;
    return step.notice || t('gate_' + step.gate);
  }
  function hintOf(step) {   // 서버가 관문 안내를 hint 칸에도 붙여 주면(feat/builder-v02) 두 번 안 보이게 뺀다
    var n = gateNotice(step), h = step.hint || '';
    if (n && h) h = h.split(' · ').filter(function (x) { return x !== n; }).join(' · ');
    return h || null;
  }

  // ───────────── v2: 호버 복합 단계 (부모 점선 + 자식 실선, 자식이 보이면 자동으로 다음 단계) ─────────────
  var HOVER_WAIT_MS = 1800, HOVER_IDLE_MS = 7000;
  var hv = null, hoverParent = null, hoverKey = null, hoverMiss = 0, hl2 = null;
  function hoverTipText(step, el) {
    var nm = step.locator && step.locator.name;
    return (nm ? t('hoverTip', nm) : t('hoverTipX')) + (parentNavigates(el, step) ? t('hoverNoClick') : '');
  }
  // 부모를 누르면 다른 화면으로 가나: 지도가 알면 지도대로(navigates/same), 모르면 화면에서 본다(진짜 주소가 있는 링크)
  function parentNavigates(el, step) {
    var pc = step && step.hover && step.hover.parent_click;
    if (pc) return pc === 'navigates';
    var a = el && el.closest && el.closest('a[href]'), h = a && a.getAttribute('href');
    return !!(h && h !== '#' && !/^javascript:/i.test(h));
  }
  // mode parent = 호버 단계(자식이 보이면 서버에 '마침' 보내고 다음으로), reopen = 메뉴 안 단계인데 닫혀서 부모를 다시 가리킴,
  // child = 메뉴 안 단계 테두리 중(자식이 다시 숨으면 reopen)
  function hoverWatch(mode, step, el) {
    // 같은 단계를 다시 그린 것이면(응답마다 step 객체는 새것) 타이머/올린 시각을 그대로 둔다
    if (hv && hv.mode === mode && hv.el === el && hv.pos === S.pos && hv.step.action_id === step.action_id) {
      hv.step = step; if (mode === 'parent') hv.next = S.nextStep; else hv.next = step;
      return;
    }
    if (hv) clearInterval(hv.timer);
    hv = { mode: mode, step: step, el: el, pos: S.pos, next: mode === 'parent' ? S.nextStep : step, t0: Date.now(), over: 0, direct: false, sent: false };
    if (mode === 'parent') { hoverParent = el; hoverKey = step.action_id; hv.box = menuBox(el); hv.hidden0 = hiddenLinks(hv.box); }
    hv.timer = setInterval(hoverTick, 150);
    host.setAttribute('data-hover', mode);
    lastRect = '';   // 말풍선 자리(호버 메뉴 안 단계는 오른쪽)를 다시 잼
  }
  function hoverStop() {
    if (hv) clearInterval(hv.timer);
    hv = null;
    hideRing2();
    host.removeAttribute('data-hover'); host.removeAttribute('data-direct');
  }
  function menuBox(el) { return (el.closest && el.closest('li')) || el.parentElement || el; }
  function hiddenLinks(box) {
    return Array.prototype.filter.call(box.querySelectorAll('a[href],button,[role=menuitem]'), function (e) { return !shown(e); });
  }
  // 펼쳐질 자식 찾기: locator css 후보 중 role + (마스킹한) 이름이 같고, 보이고, 가운데가 안 가려진 것.
  // 묶음 슬롯(메뉴 링크 여러 개를 빌더가 슬롯 하나로 접음)이면 이름 = 서버 slot_hint(없으면 이름 상관없이 '메뉴가 열렸다'만)
  function findShown(loc, hint) {
    var A = G.axisObserve, m = A.mask, cands = [], slot = loc && loc.name_match === 'slot';
    if (!loc) return null;
    try { cands = loc.css ? A.queryCss ? A.queryCss(loc) : Array.prototype.slice.call(document.querySelectorAll(loc.css)) : []; } catch (x) { cands = []; }
    if (!cands.length && hv && hv.box) cands = Array.prototype.slice.call(hv.box.querySelectorAll('a[href],button,[role=menuitem]'));
    for (var i = 0; i < cands.length; i++) {
      var e = cands[i];
      if (!shown(e)) continue;
      var d = A.inspect(e);
      if ((d.role || null) !== (loc.role || null)) continue;
      if (slot ? (hint && (d.name || '').trim() !== hint) : m(d.name || '') !== m(loc.name || '')) continue;
      var h = A.hitTest(e);
      if (h.measured && (!h.covered || h.hit === host)) return e;
    }
    return null;
  }
  function hoverTick() {
    if (!hv || S.phase !== 'guide' || S.stuck) return;
    if (hv.mode === 'child') {
      if (!shown(hv.el)) { var st = hv.step; hoverStop(); reopen(st); render(); }
      return;
    }
    var c = hv.next && hv.next.locator ? findShown(hv.next.locator, hv.next.slot_hint) : null;
    var opened = c || (!(hv.next && hv.next.locator) && (hv.hidden0 || []).some(shown));   // 다음 단계 locator가 없으면(확인 필요) 메뉴가 열렸는지만
    if (opened) {
      if (hv.mode === 'reopen') { var s2 = hv.step; hoverStop(); if (c) { highlight(c, s2); render(); } else later('dom', 50); return; }
      if (c) drawRing2(c, '');
      if (!hv.sent) {   // 호버 단계 마침 -> 서버가 다음(메뉴 안) 단계로
        hv.sent = true;
        S.filledNow = { pos: S.pos, action_id: hv.step.action_id }; S.lastDid = 'followed';
        check('hover');
      }
      return;
    }
    if (hv.mode === 'parent' && !hv.direct && ((hv.over && Date.now() - hv.over > HOVER_WAIT_MS) || Date.now() - hv.t0 > HOVER_IDLE_MS) && directUrl()) {
      hv.direct = true;
      host.setAttribute('data-direct', '1');
      render();
    }
  }
  function onPageOver(e) {
    if (!hv || !isTrusted(e) || !hv.el.isConnected) return;
    var box = hv.mode === 'parent' ? hv.box : menuBox(hoverParent || hv.el);
    if (box && box.contains(e.target) && !hv.over) { hv.over = Date.now(); setTimeout(hoverTick, 60); }
  }
  // 메뉴 안 단계의 부모 = 서버가 준 앞 호버 단계(prev_step) locator로 지금 화면에서 찾은 것(페이지를 새로 열어도, 다른 경로의 옛 부모는 안 씀)
  function parentFor() {
    var pv = S.prevStep;
    if (!pv || pv.kind !== 'hover' || !pv.locator) return null;
    if (hoverParent && hoverParent.isConnected && hoverKey === pv.action_id) return hoverParent;
    if (hoverKey === pv.action_id && Date.now() - hoverMiss < 1000) return null;   // 방금 못 찾음: 1초에 한 번만 다시 관측
    hoverParent = null; hoverKey = pv.action_id; hoverMiss = Date.now();
    try { var sn = snap(), r = G.axisObserve.resolve(pv.locator, sn.obs); if (r.index != null) hoverParent = sn.nodes[r.index] || null; } catch (e) { hoverParent = null; }
    return hoverParent;
  }
  function canReopen(step) {
    var p = step && S.pos > 0 ? parentFor() : null;
    return !!(p && shown(p));
  }
  function reopen(step) {
    var p = parentFor(), nm = (S.prevStep.locator && S.prevStep.locator.name) || nameOf(p);
    drawRing(p, step, nm ? t('hoverAgain', nm) : t('hoverAgainX'), 'hover');
    hoverWatch('reopen', step, p);
  }
  // 메뉴가 안 열릴 때 '바로 가기': 지도가 아는 다음 단계 GET 주소(값 자리 없는 틀), 틀에 '*'가 있으면 숨은 자식 링크 href가 그 틀에 맞을 때만.
  // 같은 출처 http(s)만. 사용자가 버튼을 눌러야 이동한다
  function directUrl() {
    var tpl = hv && hv.step.hover && hv.step.hover.child_url, u = null;
    if (!tpl) return null;
    if (!/[*{]/.test(tpl)) u = tpl;
    else {
      var loc = hv.next && hv.next.locator, cs = [];
      try { cs = loc && loc.css ? G.axisObserve.queryCss(loc) : []; } catch (x) { cs = []; }
      var re = new RegExp('^' + tpl.split('*').map(function (p) { return p.replace(/[.+?^${}()|[\]\\]/g, '\\$&'); }).join('[^/]+') + '/?$');
      var want = loc && (loc.name_match === 'slot' ? hv.next.slot_hint : loc.name), m = G.axisObserve.mask;
      cs.forEach(function (e) {   // 숨은 메뉴 링크: 이름(글자)이 다음 단계와 같은 것만
        var txt = (e.textContent || '').trim();
        if (u || !want || (loc.name_match === 'slot' ? txt !== want : m(txt) !== m(want))) return;
        try { var x = new URL(e.href); if (re.test(x.pathname + x.search)) u = x.href; } catch (y) { /* no href */ }
      });
    }
    if (!u) return null;
    try {
      var url = new URL(u, location.href);
      return url.origin === location.origin && /^https?:$/.test(url.protocol) ? url.href : null;
    } catch (e) { return null; }
  }
  function kbOpen() {   // 키보드 대안: 부모에 포커스만 옮김(누르지 않음). :focus-within 메뉴는 이것만으로 열린다
    var p = hv && (hv.mode === 'parent' ? hv.el : hoverParent);
    if (!p) return;
    try { p.focus({ preventScroll: true }); } catch (e) { /* not focusable */ }
    if (hv) hv.over = hv.over || Date.now();
    var nav = parentNavigates(p, hv && hv.mode === 'parent' ? hv.step : S.prevStep);
    setTier(S.tier || 'green', t('kbHint') + (nav ? t('kbHintEnter') : ''));
    render();
  }
  function drawRing2(el, cls) { hl2 = { el: el, cls: cls }; $('.ring2').className = 'ring2' + (cls ? ' ' + cls : ''); $('.ring2').hidden = false; placeRing2(); }
  function hideRing2() { hl2 = null; $('.ring2').hidden = true; host.removeAttribute('data-ring2-rect'); }
  function placeRing2() {
    if (!hl2) return;
    if (!hl2.el.isConnected || !shown(hl2.el)) { $('.ring2').hidden = true; host.removeAttribute('data-ring2-rect'); return; }
    var r = hl2.el.getBoundingClientRect(), g = $('.ring2'), pad = 6;
    g.hidden = false;
    g.style.left = (r.left - pad) + 'px'; g.style.top = (r.top - pad) + 'px';
    g.style.width = (r.width + 2 * pad) + 'px'; g.style.height = (r.height + 2 * pad) + 'px';
    host.setAttribute('data-ring2-rect', [Math.round(r.left), Math.round(r.top), Math.round(r.width), Math.round(r.height)].join(','));
  }

  // ───────────── v2: 반복 감지 (같은 단계를 사용자 행동 뒤에 3번 그리면 멈추고 고르게 함, 조용히 반복하지 않음) ─────────────
  // 페이지를 옮겨도 이어서 세도록 저장소에 '시각 횟수 rev|pos|action_id'만 둔다(경로/locator 없음, 2분)
  // 셈: 페이지 다시 열림/입력 마침/다시 확인 뒤, 또는 테두리를 따라 누른(did=followed) 클릭/입력/주소 변화 뒤. 엉뚱한 곳 클릭이나 페이지가 스스로 주소를 바꾼 건 안 셈
  var REP_KEY = KEY + ':rep', REP_TTL_MS = 120000, REP_MAX = 3, REP_ANY = ['load', 'filled', 'retry'], REP_FOLLOWED = ['click', 'url', 'input'];
  var rep = { key: null, n: 0 };
  function repeatHit(step, reason, did) {
    var k = S.rev + '|' + S.pos + '|' + step.action_id;
    if (rep.key !== k) { rep = { key: k, n: 1 }; }
    else if (REP_ANY.indexOf(reason) >= 0 || (REP_FOLLOWED.indexOf(reason) >= 0 && did === 'followed')) rep.n++;
    else return false;
    store.set(REP_KEY, Date.now() + ' ' + rep.n + ' ' + k).catch(noop);
    return rep.n >= REP_MAX;
  }
  function repReset() { rep = { key: null, n: 0 }; store.remove(REP_KEY).catch(noop); }
  function repRestore(mark) {
    var p = (mark || '').split(' ');
    if (p.length === 3 && Date.now() - Number(p[0]) < REP_TTL_MS) rep = { key: p[2], n: Number(p[1]) || 0 };
  }
  function repeatStop(ev, lat, t0, note, alreadyLogged) {
    clearHl();
    S.phase = 'lost'; S.stuck = true;
    setTier('red', t('repeatLost'));
    host.setAttribute('data-stuck', '1');
    note.decision = 'widget_repeat';
    if (!alreadyLogged) post(ev, lat, t0, note, 'fallback');
    render();
  }

  // ───────────── 무결성(운영자 모드에서 페이지가 내장 함수를 바꿨나) ─────────────
  function showIntegrity(ig) {
    if (!ig) return;
    var state = !ig.ok ? 'polluted' : (ig.polluted && ig.polluted.length ? 'neutralized' : 'ok');
    host.setAttribute('data-integrity', state);
    var msg = state === 'polluted' ? t('polluted') : state === 'neutralized' ? t('neutralized') : '';
    $$('.integrity').forEach(function (n) { n.textContent = msg; n.hidden = !msg; });
  }

  // ───────────── 질문 → 후보 + 경로 미리보기 (서버 세션 만들기) ─────────────
  function ask(q) {
    q = (q || '').trim();
    if (!q) return;
    bump();
    var my = epoch;
    if (S.token) sapi('/end', {}).catch(noop);   // 시작 안 한 이전 질문의 세션
    repReset();
    S = Object.assign(fresh(), { phase: 'panel', query: q, lastQuery: q });
    S.lat = { t_enter: performance.now() };
    setStatus(t('searching'));
    var sn = snap();
    showIntegrity(sn.obs.integrity);
    return api('/session', { site: cfg.site, query: q, current: brief(sn.obs), client: cfg.client, lang: LANG }).then(function (r) {
      if (my !== epoch) return;
      S.token = r.token; S.sid = r.session_id; S.result = r; S.plan = r.plan; S.rev = r.rev; S.entryUrl = r.entry_url;
      S.lat.server_ms = r.latency_ms.total_ms;
      // 후보는 있는데 여기서 갈 수 있는 것이 하나도 없으면(plan 없음) 빈 상태로 두지 않고 말해 준다(fresh fr14 '문의')
      // (design-v2 1단계) 닫힌 선택지 대조가 걸려 못 찾음이면 근거(칸, 요청 값, 가능한 값)를 말해 준다
      var oc = r.options_check && r.options_check.mode === 'on' && !r.candidates.length ? r.options_check : null;
      setStatus(oc ? t('optMissing', oc.slot, oc.value, oc.options.join(', '), oc.volatile ? t('optSeen') : '')
        : !r.candidates.length ? t('notFound') : r.plan ? '' : t('chooseNoRoute'));
      S.phase = r.plan ? 'preview' : 'panel';
      render();
      S.lat.preview_ms = Math.round((performance.now() - S.lat.t_enter) * 10) / 10;
    }).catch(function (err) { setStatus(t('noServer', err.message)); });
  }
  function choose(i) {
    setStatus(t('routing'));
    var sn = snap(), my = epoch;
    return sapi('/choose', { i: i, current: brief(sn.obs) }).then(function (v) {
      if (my !== epoch) return;
      if (!v.plan || v.chosen !== i) { setStatus(t('chooseNoRoute')); return; }
      S.result.chosen = i; apply(v);
      setStatus(''); render();
    }).catch(function (err) { if (my !== epoch) return; if (err.status === 401) return expired(); setStatus(t('noServer', err.message)); });
  }
  function start() {
    bump();
    S.phase = 'guide'; S.pos = 0; S.step = S.plan && S.plan.steps[0] || null;
    S.lat.t_start = performance.now();
    repReset();
    setTier('green', '');
    save(); render(); attach();
    focusText();
    return check('start');
  }

  // ───────────── 그리기 ─────────────
  function setStatus(t) { $('.status').textContent = t; }
  function setTier(t, msg) { S.tier = t; S.msg = msg; }
  function render() {
    var p = S.phase, guiding = ['guide', 'confirm', 'pick', 'lost', 'done', 'absent', 'mismatch'].indexOf(p) >= 0;
    // 사용자가 봐야 하는 상태(확인, 고르기, 길 잃음, 끝, 목록에 없음, 대상 다름, 창 닫기 우회, 노랑/빨강 메시지)는 접힌 카드를 다시 폄
    if (['confirm', 'pick', 'lost', 'done', 'absent', 'mismatch'].indexOf(p) >= 0 || dt || S.tier === 'yellow' || S.tier === 'red') S.min = false;
    if (!S.min) host.removeAttribute('data-fabside');
    $('.panel').hidden = !(p === 'panel' || p === 'preview');
    $('.fab').setAttribute('aria-expanded', String(!$('.panel').hidden));
    $('.fab').hidden = guiding && !S.min;
    $('.bar').hidden = !guiding || !!S.min;
    renderFab(guiding);
    var dlgWasHidden = $('.dialog').hidden, key = S.rev + ':' + S.pos + ':' + (S.step && S.picked[S.step.idx] || '');
    $('.dialog').hidden = p !== 'confirm';
    host.setAttribute('data-phase', p);
    host.setAttribute('data-pos', String(S.pos));
    host.setAttribute('data-n', String(S.plan ? S.plan.steps.length : 0));
    host.setAttribute('data-tier', S.tier || '');
    host.setAttribute('data-src0', S.plan && S.plan.steps[0] ? S.plan.steps[0].src : '');
    if (TEST) host.setAttribute('data-session', S.sid || '');
    host.setAttribute('data-listeners', String(L.length));
    host.setAttribute('data-latency', JSON.stringify(S.lat || {}));
    var st = cur(), gn = p === 'guide' && !dt ? gateNotice(st) : null;
    host.setAttribute('data-kind', guiding && st ? st.kind : '');
    if (gn) host.setAttribute('data-gate', st.gate); else host.removeAttribute('data-gate');
    if (!S.stuck) host.removeAttribute('data-stuck');
    if (hl.el) host.setAttribute('data-hl', '1'); else { host.removeAttribute('data-hl'); host.removeAttribute('data-hl-rect'); }
    renderPanel();
    if (guiding) renderBar();
    if (hl.el && guiding) dockBar(hl.el.getBoundingClientRect());
    else if (p === 'pick' && pickEls) { var u = unionRect(pickEls); if (u) dockBar(u); }   // 고를 목록을 카드가 가리지 않게
    // 열려 있는 동안 다시 그리면 체크가 풀려서 같은 단계면 안 그림. 다른 확인 단계로 바뀌었으면(rev/pos) 반드시 새로 그림
    if (p === 'confirm' && (dlgWasHidden || dlgKey !== key)) renderDialog();
    dlgKey = p === 'confirm' ? key : null;
    placeDialog();
    announce();
  }
  var dlgKey = null;
  // 런처: 안내 카드를 접으면 진행 점(단계 n/N)과 '펼치기' 이름
  function renderFab(guiding) {
    var fab = $('.fab'), dot = fab.querySelector('.fdot'), n = S.plan ? S.plan.steps.length : 0;
    if (guiding && S.min) {
      if (!dot) dot = fab.appendChild(el('span', { class: 'fdot', 'aria-hidden': 'true' }));
      dot.textContent = (S.pos + 1) + '/' + n;
      fab.setAttribute('aria-label', t('resumeAria', S.pos + 1, n));
    } else {
      if (dot) dot.remove();
      fab.setAttribute('aria-label', t('fabAria'));
    }
  }
  function renderPanel() {
    var r = S.result, cands = $('.cands'), prev = $('.preview');
    // 라운지: 결과가 없으면 첫 화면(안내 방식 + 최근 찾은 일), 있으면 같은 화면에 결과와 '처음 화면으로'
    var hasRes = !!(r && (r.candidates.length || S.plan));
    $('.back').hidden = !hasRes;
    if (hasRes) host.setAttribute('data-has-result', ''); else host.removeAttribute('data-has-result');
    var rec = $('.recent'), last = !hasRes && S.lastQuery && S.lastQuery !== S.query ? S.lastQuery : '';   // 방금 실패한 요청은 다시 안 보임
    rec.hidden = !last;
    $('.home').hidden = hasRes || !last;      // 안내 방식은 제목 옆 (i) 팝오버로 옮겼으므로, 최근 항목이 없으면 이 칸은 비어 있다
    if (last) $('.again').textContent = last;
    cands.hidden = !(r && r.candidates.length);
    prev.hidden = !(S.phase === 'preview' && S.plan);
    if (!cands.hidden) {
      var ul = cands.querySelector('ul');
      ul.textContent = '';
      $('.n-c').textContent = String(r.candidates.length);
      // 처음에는 고른 후보 하나만, 나머지는 '다른 후보 N개' 뒤에. 한 칸 패널에서 가는 길(되돌릴 수 없는 마지막 단계까지)이 같이 보이게
      var TOP = 1, extra = r.candidates.length - TOP;
      r.candidates.forEach(function (c, i) {
        var b = el('button', { type: 'button', 'aria-pressed': String(i === r.chosen), 'data-i': String(i) });
        b.appendChild(el('span', {}, c.text));
        // 부제: 단계 수(또는 갈 수 없음) · 되돌릴 수 없음 · 목표가 있는 화면 이름(지도 예시 제목이라 맨 뒤에)
        var sub = b.appendChild(el('span', { class: 'sub' }, c.reachable ? nSteps(c.n_steps) : t('unreachable')));
        if (c.ends_irreversible) { sub.appendChild(document.createTextNode(' · ')); sub.appendChild(el('span', { class: 'irr' }, t('irrev'))); }
        if (c.state_title) sub.appendChild(document.createTextNode(' · ' + t('screenOf', c.state_title)));
        if (!c.reachable) b.disabled = true;
        listen(b, 'click', function () { choose(i); });
        var li = ul.appendChild(el('li'));
        li.appendChild(b);
        if (i !== r.chosen && !S.allCands && !(r.chosen == null && i < TOP)) li.hidden = true;
      });
      var more = cands.querySelector('.more');
      if (more) more.remove();
      if (extra > 0) {
        more = cands.appendChild(el('button', { type: 'button', class: 'more', 'aria-expanded': String(!!S.allCands) },
          S.allCands ? t('lessCands') : t('moreCands', extra)));
        listen(more, 'click', function () { S.allCands = !S.allCands; render(); });
      }
    }
    if (!prev.hidden) {
      var ol = prev.querySelector('ol');
      ol.textContent = '';
      $('.n-s').textContent = nSteps(S.plan.steps.length);
      S.plan.steps.forEach(function (s) {
        var li = rich(el('li'), s.text);
        if (s.irreversible === 'yes') li.appendChild(el('span', { class: 'badge' }, t('irrev')));
        else if (s.confirm) li.appendChild(el('span', { class: 'badge unk' }, t('needConfirm')));
        else if (s.warning) li.appendChild(el('span', { class: 'badge unk' }, t('unknownResult')));
        else if (gateNotice(s)) li.appendChild(el('span', { class: 'badge gate' }, t('gateBadge_' + s.gate)));
        if (hintOf(s)) li.appendChild(el('span', { class: 'sub' }, hintOf(s)));
        ol.appendChild(li);
      });
      if (!S.plan.steps.length) ol.appendChild(el('li', {}, t('already')));
      // 경고는 단계 줄(배지 + 손 라벨)에 한 번만. 아래 한 줄은 확인 규칙만 말한다(예전에는 같은 경고를 세 번 말함)
      var last = S.plan.steps[S.plan.steps.length - 1], warn = prev.querySelector('.warn');
      warn.hidden = !(last && last.warning);
      // 확인을 받는 마지막 단계는 확인 규칙 한 줄, 확인 없이 경고만 있는 단계(결과 모르는 링크 등)는 서버 경고 그대로
      warn.textContent = !(last && last.warning) ? '' : last.confirm || last.irreversible === 'yes' ? t('lastWarn') : last.warning;
    }
  }
  function nSteps(n) { return n === 1 && LANG === 'en' ? '1 step' : t('nSteps', n); }
  function goalText() {
    var r = S.result, c = r && r.candidates && r.candidates[r.chosen];
    return c ? c.text : '';
  }
  function labelled(node, label, text) {   // <b>라벨</b> 글 (라벨도 읽히게 글자로 둠)
    node.textContent = '';
    if (!text) return;
    node.appendChild(el('b', {}, label));
    rich(node.appendChild(el('span')), text);
  }
  // 문장 안의 '요소 이름'은 칩으로 보이게. 글자(따옴표 포함)는 그대로 둔다: 테스트·하네스·스크린리더가 같은 문장을 읽음
  function rich(node, text) {
    node.textContent = '';
    var re = /'([^']{1,80})'/g, i = 0, m;
    text = String(text || '');
    while ((m = re.exec(text))) {
      if (m.index > i) node.appendChild(document.createTextNode(text.slice(i, m.index)));
      var c = node.appendChild(el('span', { class: 'chip' }));
      c.appendChild(el('span', { class: 'q' }, "'")); c.appendChild(document.createTextNode(m[1])); c.appendChild(el('span', { class: 'q' }, "'"));
      i = m.index + m[0].length;
    }
    if (i < text.length) node.appendChild(document.createTextNode(text.slice(i)));
    return node;
  }
  function renderBar() {
    var step = cur(), n = S.plan ? S.plan.steps.length : 0, bar = $('.bar'), extra = $('.extra');
    bar.setAttribute('data-t', S.tier || '');
    $('.tier').setAttribute('data-t', S.tier || '');
    $('.count').textContent = S.phase === 'done' ? t('done') : S.stuck ? t('notSure') : S.phase === 'lost' ? t('lost')
      : S.phase === 'absent' ? t('absentTitle') : S.phase === 'mismatch' ? t('mismatchTitle') : t('stepOf', S.pos + 1, n);
    $('.prog i').style.setProperty('--p', (S.phase === 'done' ? 100 : n ? Math.round(100 * Math.min(S.pos + 1, n) / n) : 0) + '%');
    labelled($('.goal'), t('goal'), goalText());
    var active = !(S.phase === 'done' || S.phase === 'lost' || !step);
    var un = step && hl.el && hl.step === step && !dt ? unnamedPlace(hl.el, step) : null;
    var stopMsg = S.phase === 'absent' && S.absent ? t('absent', S.absent.want)
      : S.phase === 'mismatch' && S.mismatch ? t('mismatch', S.mismatch.want, S.mismatch.fp) : null;   // (design-v2 2단계) 멈춘 까닭이 본문
    rich($('.text'), !active ? '' : stopMsg ? stopMsg : dt ? t('detourTitle') : step.text + (un ? t('placeTip', un) : ''));
    $('.hint').textContent = active && !dt && hintOf(step) ? hintOf(step) : '';
    var nx = S.plan && S.plan.steps[S.pos + 1];
    if (active && !dt && S.phase !== 'confirm' && !stopMsg && nx) labelled($('.next'), t('next'), nx.text);
    else labelled($('.next'), t('next'), active && !dt && S.phase !== 'confirm' && !stopMsg ? t('nextLast') : '');
    var gn = S.phase === 'guide' && !dt ? gateNotice(step) : null;
    $('.bar .gate').textContent = gn || ''; $('.bar .gate').hidden = !gn;
    $('.msg').textContent = S.msg || '';
    $('.stop').textContent = S.phase === 'done' ? t('closeBar') : t('stop');
    extra.textContent = '';
    if (S.phase === 'pick') renderPick(extra, step);
    if (S.phase === 'absent' && S.absent) renderAbsent(extra, step);
    if (S.phase === 'mismatch' && S.mismatch) renderMismatch(extra, step);
    if (S.phase === 'lost') {
      var row = extra.appendChild(el('div', { class: 'row' }));
      var again = row.appendChild(el('button', { type: 'button', class: 'restart primary' }, t('restart')));
      listen(again, 'click', restartHere);
      if (S.stuck) renderStuck(row, extra);
      if (S.entryUrl) row.appendChild(el('a', { href: S.entryUrl, class: 'home' }, t('home')));
    }
    var acts = el('div', { class: 'row' });
    if (S.phase === 'guide' && S.tier === 'red' && !hl.el) {
      var b = acts.appendChild(el('button', { type: 'button', class: 'retry' }, t('retry')));
      listen(b, 'click', function () { check('retry'); });
    }
    // 호버 메뉴 안 단계는 포커스를 옮기면 메뉴가 닫혀서 안 보임(대신 '키보드로 메뉴 열기' 흐름)
    if (S.phase === 'guide' && hl.el && !dt && step && step.kind !== 'hover' && host.getAttribute('data-hover') !== 'child' && focusable(hl.el)) renderGoto(acts);
    if (S.phase === 'guide' && step && step.in_place && (step.kind === 'type' || step.kind === 'select')) {
      var d = acts.appendChild(el('button', { type: 'button', class: 'filled' }, t('filled')));
      listen(d, 'click', function () { markFilled(); S.lastDid = 'followed'; check('filled'); });
    }
    if (S.phase === 'guide' && hv && (hv.mode === 'parent' || hv.mode === 'reopen')) renderHover(acts, extra);
    if (S.phase === 'guide' || S.phase === 'pick') renderImLost(acts);
    if (acts.children.length) extra.appendChild(acts);
  }
  // 키보드 길: 테두리 친 요소로 포커스만 옮긴다(누르지 않음). 사용자가 Enter/Space로 직접 누른다
  function focusable(e) {
    try { return !e.disabled && (e.tabIndex >= 0 || e.matches('a[href],button,input,select,textarea,summary')); } catch (x) { return false; }
  }
  function renderGoto(acts) {
    var g = acts.appendChild(el('button', { type: 'button', class: 'goto', 'aria-label': t('gotoAria') }, t('goto')));
    listen(g, 'click', function () { if (hl.el) { try { hl.el.focus({ preventScroll: true }); } catch (e) { /* not focusable */ } } });
  }
  // v2 호버: 키보드 대안(부모에 포커스), 메뉴가 안 열리면 '바로 가기'(사용자가 눌러야 이동)
  function renderHover(acts, extra) {
    var k = acts.appendChild(el('button', { type: 'button', class: 'kbopen' }, t('kbOpen')));
    listen(k, 'click', kbOpen);
    var u = hv.direct ? directUrl() : null;
    if (u) {
      extra.appendChild(el('p', { class: 'sub' }, t('directNote')));
      var d = acts.appendChild(el('button', { type: 'button', class: 'direct primary' }, t('direct')));
      listen(d, 'click', function () { S.lastDid = 'followed'; store.set(DID_KEY, String(Date.now())).catch(noop); location.assign(u); });
    }
  }
  // v2 반복으로 멈춤: 여기서 다시 찾기(위) / 가는 길 보기 / 안내 그만하기
  function renderStuck(row, extra) {
    var r = row.appendChild(el('button', { type: 'button', class: 'route-toggle', 'aria-expanded': String(!!S.showRoute) }, S.showRoute ? t('routeHide') : t('routeShow')));
    listen(r, 'click', function () { S.showRoute = !S.showRoute; render(); });
    var x = row.appendChild(el('button', { type: 'button', class: 'stop2' }, t('stopHere')));
    listen(x, 'click', function () { stop(true); });
    if (S.showRoute && S.plan) {
      var ol = extra.appendChild(el('ol', { class: 'route' }));
      S.plan.steps.forEach(function (s, i) {
        ol.appendChild(rich(el('li', i === S.pos ? { class: 'now' } : {}), s.text + (i === S.pos ? t('routeNow') : '')));
      });
    }
  }
  // 안내 중 "길을 모르겠어요": 지금 화면에서 목표까지 경로를 다시 짠다(서버 restart)
  function renderImLost(row) {
    var b = row.appendChild(el('button', { type: 'button', class: 'imlost', 'aria-label': t('imLostAria') }, t('imLost')));
    listen(b, 'click', restartHere);
  }
  // (design-v2 2단계) '목록에 없어요': 추측해서 고르지 않는다. 사용자가 직접 고르거나 그만
  function renderAbsent(extra, step) {
    var row = extra.appendChild(el('div', { class: 'row' }));
    var pb = row.appendChild(el('button', { type: 'button', class: 'absent-pick primary' }, t('absentPick')));
    listen(pb, 'click', function () {
      S.phase = 'pick'; S.pickNote = ''; S.pickConfirm = !!step.confirm && !S.target; S.pickItems = S.absent.items; pickEls = absentEls;
      render();
    });
    var x = row.appendChild(el('button', { type: 'button', class: 'stop2' }, t('stopHere')));
    listen(x, 'click', function () { stop(true); });
  }
  // (design-v2 2단계) 누를 대상이 요청과 다름: 테두리 없이 멈춤. '이 항목이 맞아요' = 사용자가 직접 고른 것으로 서버에 남긴 뒤 다시 대조
  function renderMismatch(extra, step) {
    var row = extra.appendChild(el('div', { class: 'row' }));
    var again = row.appendChild(el('button', { type: 'button', class: 'restart primary' }, t('mismatchAgain')));
    listen(again, 'click', function () { S.mismatch = null; S.phase = 'guide'; restartHere(); });
    var use = row.appendChild(el('button', { type: 'button', class: 'mismatch-use' }, t('mismatchUse')));
    listen(use, 'click', function () {
      var fp = S.mismatch.fp;
      S.mismatch = null; S.target = null; S.bindRes = {}; S.phase = 'confirm';
      sapi('/pick', { pos: S.pos, action_id: step.action_id, name: fp }).catch(noop).then(function () { return check('pick'); });
    });
    var x = row.appendChild(el('button', { type: 'button', class: 'stop2' }, t('stopHere')));
    listen(x, 'click', function () { stop(true); });
  }
  function renderPick(extra, step) {
    if (S.pickNote) extra.appendChild(el('p', { class: 'sub live-msg' }, S.pickNote));
    extra.appendChild(el('p', { class: 'sub' }, t('pickQ')));
    var f = extra.appendChild(el('input', { type: 'text', class: 'filter', 'aria-label': t('pickFilterAria'), placeholder: t('pickFilterPh') }));
    var box = extra.appendChild(el('div', { class: 'picks', role: 'list' }));
    function fill() {
      var q = f.value.trim().toLowerCase();
      box.textContent = '';
      (S.pickItems || []).filter(function (n) { return !q || n.toLowerCase().indexOf(q) >= 0; }).forEach(function (n) {
        var b = box.appendChild(el('div', { role: 'listitem' })).appendChild(el('button', { type: 'button', class: 'pick' }, n));
        listen(b, 'click', function () {
          S.picked[step.idx] = n; S.lastDid = null;
          var pr = sapi('/pick', { pos: S.pos, action_id: step.action_id, name: n }).catch(noop);   // 페이지를 옮겨도 기억
          S.pickNote = '';
          if (S.pickConfirm && S.live && step.target_check) {   // (design-v2 2단계) 고른 줄로 대상 대조를 거친 뒤 확인 창
            S.pickConfirm = false; S.phase = 'confirm'; S.target = null;
            pr.then(function () { return check('pick'); });
            return;
          }
          if (S.pickConfirm) { S.pickConfirm = false; S.phase = 'confirm'; render(); return; }   // 이제 그 항목으로 확인 창
          S.phase = 'guide';
          if (step.confirm) {   // 확인 단계에서 확인 뒤 고름/바꿈: 서버가 (다른 항목이면) 확인을 지웠는지 물어본 뒤에만 그림
            clearHl(); render(); focusText();
            pr.then(function () { return check('pick'); });
            return;
          }
          var sn = snap(), t0 = performance.now();
          showStep(sn, { tier: S.tier, locate_verdict: 'same', user_did: 'followed' }, {}, t0,
            { plan_step: S.pos, reason: 'pick', decision: 'pick' }, false);
          focusText();   // 고른 버튼이 목록과 같이 사라지므로 포커스를 막대로
        });
      });
      if (!box.children.length) box.appendChild(el('p', { class: 'sub' }, t('pickNone')));
    }
    listen(f, 'input', fill);
    fill();
  }
  // 확인 창 설명: 서버 경고가 늘 먼저, 손 라벨은 그 뒤 문장으로(띄어쓰기 지킴). 라벨은 지도(페이지 글자에서 온 LLM 라벨 포함)라
  // '되돌릴 수 있어요' 같은 글이 경고를 대신하지 못하게 경고는 빼지 않는다(리뷰 2026-11-07, feat/ui-redesign)
  function consequence(step) {
    var w = (step.warning || '').trim(), h = (step.hint || '').trim();
    return [w, h ? h.replace(/[.\s]*$/, '.') : ''].filter(Boolean).join(' ');
  }
  function renderDialog() {
    var step = cur(), yes = step.irreversible === 'yes';
    $('.dialog').setAttribute('data-kind', yes ? 'yes' : 'unk');
    $('#axis-dlg-t').textContent = yes ? t('dlgTitle') : t('dlgTitleUnk');
    $('.ack-t').textContent = yes ? t('ack') : t('ackUnk');
    var pk = S.picked[step.idx];
    // 경고 먼저, 고른 항목(페이지 글자)은 그 뒤에(페이지가 '취소 가능' 같은 글을 경고 앞에 끼우지 못하게, 리뷰 2026-11-07)
    // 항목 목표(서버 step.item, 지도 items/ 파일의 페이지 글자)면 무엇에 대한 확인인지 이름을 같이 보인다(경고 뒤, docs/builder-templates.md)
    // 항목을 서버가 안 묶었으면, 이 경로 앞 단계에서 사용자가 목록에서 고른 항목(마지막 것)을 대상으로 보인다(다른 항목 확인을 사람이 알아채게)
    var prevPk = null;
    Object.keys(S.picked).forEach(function (k) { if (+k < step.idx && (prevPk === null || +k > prevPk[0])) prevPk = [+k, S.picked[k]]; });
    // 사용자가 앞 단계에서 실제로 고른 항목이 먼저(서버가 묶은 이름과 다르면 둘 다 보여 어긋남이 보이게, 리뷰 M6). 쪽 번호처럼 글자가 없는 것은 빼고
    var mine = prevPk && /[A-Za-z\u3131-\uD79D]{2}/.test(prevPk[1]) ? prevPk[1] : null;
    var target = mine && step.item && mine !== step.item ? mine + ' / ' + step.item : (mine || step.item);
    var it = target && target !== pk ? ' ' + t('dlgItem', target) : '';
    if (S.live && S.target) {   // (design-v2 2단계) 서버가 대조한 live 대상 지문 + 어떻게 맞았는지
      var how = S.target.how === 'user' ? t('dlgHowUser') : S.target.how === 'lexical' ? t('dlgHowLex', S.live.want || '')
        : S.target.how === 'chain' ? t('dlgHowChain') : (S.target.how === 'llm' || S.bindHow === 'llm') ? t('dlgHowLlm') : '';
      $('#axis-dlg-d').textContent = consequence(step) + ' ' + t('dlgTarget', S.target.text) + how;
    } else $('#axis-dlg-d').textContent = consequence(step) + it + (pk ? ' ' + t('dlgPicked', pk) : '');
    labelled($('.dlg-next'), t('dlgNext'), step.text);
    $('.dialog').scrollTop = 0;
    var ack = $('.ack'), show = $('.show');
    ack.checked = false; show.disabled = true;
    setTimeout(function () { ack.focus(); }, 0);
  }
  // 확인 창은 단계 막대 바로 위(막대가 위에 붙었으면 바로 아래)에 붙인다. 자리가 모자라면 화면 가운데
  function placeDialog() {
    var dlg = $('.dialog'), bar = $('.bar');
    if (dlg.hidden) return;
    dlg.style.top = ''; dlg.style.bottom = ''; dlg.style.left = ''; dlg.style.right = ''; dlg.removeAttribute('data-place');
    function center() { dlg.style.left = ''; dlg.style.right = ''; dlg.style.top = ''; dlg.style.bottom = ''; dlg.setAttribute('data-place', 'center'); }
    if (bar.hidden) { center(); return; }
    // 들어오는 움직임(translate) 중에도 자리가 맞게 레이아웃 값(offset*)으로 잰다
    var b = { top: bar.offsetTop, left: bar.offsetLeft, bottom: bar.offsetTop + bar.offsetHeight, right: bar.offsetLeft + bar.offsetWidth },
      h = dlg.offsetHeight, gap = 8, dock = bar.getAttribute('data-dock') || 'br';
    if (vw() > 520) {   // 카드와 같은 쪽(왼쪽/오른쪽)에 붙임
      dlg.style.left = dock === 'bl' || dock === 'tl' ? b.left + 'px' : 'auto';
      dlg.style.right = dock === 'bl' || dock === 'tl' ? 'auto' : (vw() - b.right) + 'px';
    }
    if (dock === 'tr' || dock === 'tl') {
      if (b.bottom + gap + h <= innerHeight - 8) { dlg.style.top = (b.bottom + gap) + 'px'; dlg.style.bottom = 'auto'; }
      else center();
    } else if (b.top - gap - h >= 8) dlg.style.bottom = (innerHeight - b.top + gap) + 'px';
    else center();
  }
  // 단계가 바뀔 때만 스크린리더에 알린다(같은 글을 다시 써서 되풀이해 읽히지 않게)
  var lastSay = '';
  function announce() {
    var p = S.phase, step = cur(), s = '';
    if (p === 'guide' && step) s = $('.count').textContent + '. ' + $('.text').textContent;
    else if (p === 'pick' && step) s = $('.count').textContent + '. ' + step.text + ' ' + t('pickQ');
    else if (p === 'confirm' && step) s = $('#axis-dlg-t').textContent + '. ' + $('#axis-dlg-d').textContent;
    else if ((p === 'absent' || p === 'mismatch') && step) s = $('.count').textContent + '. ' + $('.text').textContent;
    if (s && s !== lastSay) $('.sr-live').textContent = s;
    lastSay = s;
  }
  function focusText() { try { $('.text').focus({ preventScroll: true }); } catch (e) { /* ignore */ } }
  function restartHere() { clearHl(); S.stuck = false; S.showRoute = false; repReset(); return check('restart'); }

  // ───────────── 위젯 자체 버튼 (전부 listen = isTrusted만) ─────────────
  listen($('.fab'), 'click', function () {
    if (S.min) { S.min = false; render(); focusText(); return; }   // 접어 둔 안내 카드를 다시 폄
    if (S.phase === 'closed') S.phase = 'panel';
    else if (S.phase === 'panel' || S.phase === 'preview') S.phase = 'closed';
    render();
    if (!$('.panel').hidden) $('#axis-q').focus();
  });
  listen($('.x'), 'click', function () { S.phase = 'closed'; render(); $('.fab').focus(); });
  listen($('.min'), 'click', function () { S.min = true; render(); $('.fab').focus(); });
  // 결과 화면의 '처음 화면으로': 시작 안 한 세션을 끝내고 첫 화면(입력칸에 요청은 남김)
  listen($('.back'), 'click', function () {
    bump();
    if (S.token) sapi('/end', {}).catch(noop);
    var last = S.query || S.lastQuery;
    S = fresh(); S.phase = 'panel'; S.lastQuery = last;
    render();
    $('#axis-q').focus();   // 입력칸은 다시 만들지 않으므로 적던 요청이 그대로 남아 있다
  });
  // 제목 옆 (i): 안내 방식을 팝오버로. 누르면 열고 닫음, Esc나 다른 곳을 누르면 닫음
  function setHow(open) {
    $('.howpop').hidden = !open;
    if (open) host.setAttribute('data-how', ''); else host.removeAttribute('data-how');   // 열린 동안 패널을 팝오버가 안 잘릴 만큼 키움
    $('.info').setAttribute('aria-expanded', String(open));
  }
  listen($('.info'), 'click', function (e) { e.stopPropagation(); setHow($('.howpop').hidden); });
  listen(root, 'click', function (e) {
    var p = e.composedPath ? e.composedPath() : [];
    if (!$('.howpop').hidden && p.indexOf($('.howpop')) < 0 && p.indexOf($('.info')) < 0) setHow(false);
  });
  listen(document, 'pointerdown', function (e) {      // 위젯 밖(페이지) 누름: closed shadow라 경로에는 host만 보인다
    var p = e.composedPath ? e.composedPath() : [];
    if (!$('.howpop').hidden && p.indexOf(host) < 0) setHow(false);
  }, true);
  // 음성 입력: 브라우저 기본 음성 인식(Web Speech API). 지원하지 않으면 버튼을 뺀다. 인식한 글은 입력칸에만 넣고(자동으로 찾지 않음)
  // 사용자가 확인한 뒤 '찾기'를 누른다. 페이지가 인식 객체를 바꿔 치기해도 그 글이 바로 서버로 가지 않게 하려는 이유도 있다
  (function () {
    var btn = $('.voice'), SR = G.SpeechRecognition || G.webkitSpeechRecognition, rec = null, on = false;
    if (!SR) { btn.remove(); return; }
    function stateOff() { on = false; btn.setAttribute('aria-pressed', 'false'); btn.setAttribute('aria-label', t('voiceAria')); }
    function stop() { try { if (rec) rec.stop(); } catch (e) { /* 이미 끝남 */ } }
    listen(btn, 'click', function () {
      if (on) { stop(); return; }
      try {
        rec = new SR();
        rec.lang = LANG === 'en' ? 'en-US' : 'ko-KR';
        rec.interimResults = true; rec.continuous = false; rec.maxAlternatives = 1;
        rec.onresult = function (ev) {
          var txt = '';
          for (var i = 0; i < ev.results.length; i++) txt += ev.results[i][0].transcript;
          $('#axis-q').value = txt.slice(0, 200);
        };
        rec.onerror = function (ev) {
          var k = ev && ev.error;
          setStatus(k === 'aborted' ? '' : t(k === 'not-allowed' || k === 'service-not-allowed' ? 'voiceErrDenied' : k === 'no-speech' ? 'voiceErrNone'
            : k === 'audio-capture' ? 'voiceErrMic' : k === 'network' ? 'voiceErrNet' : 'voiceErr'));
        };
        rec.onend = function () { stateOff(); if ($('#axis-q').value) $('#axis-q').focus(); };
        setStatus('');
        rec.start();
        on = true; btn.setAttribute('aria-pressed', 'true'); btn.setAttribute('aria-label', t('voiceOn'));
        setStatus(t('voiceOn'));
      } catch (e) { stateOff(); setStatus(t('voiceErr')); }
    });
  })();
  // 최근 찾은 일: 위젯 자기 입력칸(shadow root 안)의 기본값으로만 보여 주고 바로 다시 찾는다. 페이지 입력칸은 절대 건드리지 않음
  listen($('.again'), 'click', function () { $('#axis-q').defaultValue = S.lastQuery || ''; ask(S.lastQuery); });
  // 제출은 항상 막고(페이지 이동 방지), 바로 앞에 진짜 사용자 입력(입력칸 Enter / 찾기 버튼 클릭)이 있을 때만 묻는다.
  // submit 이벤트 자체는 스크립트의 form.requestSubmit()에서도 isTrusted=true라서(측정, Chromium) 믿지 않는다
  var intent = 0;
  listen($('#axis-q'), 'keydown', function (e) { if (e.key === 'Enter') intent = performance.now(); });
  listen($('.ask button[type=submit]'), 'click', function () { intent = performance.now(); });
  N.apply(N.listen, $('.ask'), ['submit', function (e) {
    e.preventDefault();
    var fresh = intent > 0 && performance.now() - intent < 1000;
    intent = 0;
    if (fresh) ask($('#axis-q').value);
  }]);
  listen($('.start'), 'click', function () { start(); });
  listen($('.stop'), 'click', function () { stop(S.phase !== 'done'); });
  listen($('.ack'), 'change', function () { $('.show').disabled = !$('.ack').checked; });
  listen($('.show'), 'click', confirmStep);
  listen($('.cancel'), 'click', function () {
    var step = cur();
    stop(false, evBody({ action_id: step && step.action_id, user_did: 'reject', locate_verdict: 'none' }, {}, performance.now(),
      { plan_step: S.pos, reason: 'confirm', decision: 'user_reject' }, 'user_reject'));
  });
  listen(root, 'keydown', function (e) {
    if (e.key === 'Escape' && !$('.howpop').hidden) { setHow(false); $('.info').focus(); return; }
    if (e.key === 'Escape' && !$('.panel').hidden) { S.phase = 'closed'; render(); $('.fab').focus(); }
  });
  // 확인 창 "버튼 위치 보기": 진짜 클릭 + 체크 + 서버가 준 1회용 nonce. 서버가 확인을 기록해야 locator를 준다
  function confirmStep() {
    if (S.phase !== 'confirm' || !$('.ack').checked || !S.nonce) return;
    bump();
    var my = epoch;
    $('.show').disabled = true;
    return sapi('/confirm', { nonce: S.nonce }).then(function (v) {
      if (my !== epoch) return;
      apply(v);
      var sn = snap();
      showStep(sn, { tier: 'green', locate_verdict: 'same', user_did: 'followed', expected_state: cur().src }, {}, performance.now(),
        { plan_step: S.pos, reason: 'confirm', decision: 'confirmed' }, false);
      attach();
      focusText();
    }).catch(function (err) {
      if (my !== epoch) return;
      if (err.status === 401) return expired();
      setTier('yellow', t('confirmAgain'));   // nonce 만료/불일치: 서버에서 새로 받아 창을 다시 그림
      $('.dialog').hidden = true;
      return check('confirm');
    });
  }

  // ───────────── 시작 ─────────────
  G.__axisWidget = { version: VERSION, config: { server: cfg.server, site: cfg.site, client: cfg.client, lang: LANG } };
  if (TEST) { G.__axisWidget.state = function () { return JSON.parse(JSON.stringify(S)); }; G.__axisWidget.natives = N.how; }
  // 저장된 토큰이 있으면 서버에 지금 상태를 물어 이어 간다. 서버가 모르는 토큰(만료/위조)은 조용히 버림
  function resume(token, didMark) {
    if (!token) return Promise.resolve(render());
    S.token = token;
    return sapi('/state', {}).then(function (v) {
      if (['guide', 'confirm', 'lost'].indexOf(v.phase) < 0) throw new Error('not guiding');
      S.sid = v.session_id; S.query = v.query; S.result = v.result;
      apply(v);
      var age = Date.now() - Number(didMark);
      if (age >= 0 && age < DID_TTL_MS) S.lastDid = 'followed';   // 앞 페이지에서 테두리를 누르고 넘어옴
      render(); attach(); check('load');
    }).catch(function () { S = fresh(); forget(); render(); });
  }
  function resumeDone(mark) {   // 바로 앞 페이지에서 사용자가 마지막 단계를 직접 누르고 넘어옴: 끝 막대만 다시 보여 줌
    store.remove(DONE_KEY).catch(noop);
    var sp = mark.indexOf(' '), age = Date.now() - Number(mark.slice(0, sp));
    if (!(sp > 0 && age >= 0 && age < DONE_TTL_MS && mark.slice(sp + 1) === location.pathname)) return false;
    S.phase = 'done';
    setTier('green', t('doneAction'));
    render();
    return true;
  }
  function mount() {
    document.documentElement.appendChild(host);
    Promise.all([ensureObserver(), store.get(KEY), store.get(DONE_KEY), store.get(DID_KEY), store.get(REP_KEY)]).then(function (x) {
      showIntegrity(G.axisObserve.integrity ? G.axisObserve.integrity() : null);
      if (typeof x[1] === 'string' && typeof x[4] === 'string') repRestore(x[4]);
      if (typeof x[1] !== 'string' && typeof x[2] === 'string' && resumeDone(x[2])) return;
      return resume(typeof x[1] === 'string' ? x[1] : null, x[3]);
    }).then(function () {
      host.setAttribute('data-ready', '1');
    }, function (err) {
      render(); setStatus(t('noObserver', err.message)); host.setAttribute('data-ready', 'error');
    });
  }
  if (document.body) mount(); else N.apply(N.listen, document, ['DOMContentLoaded', mount]);
})();
