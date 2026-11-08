"""스크립트 사용자 입력 규칙 시험용 화면 하나(docs/harness-select.md). page.set_content로 씀(서버 없음).

모든 change/input 이벤트를 window.log에 [id, 종류, isTrusted, 값]으로 남긴다(위젯은 isTrusted change만 진행으로 침).
"""

PAGE = """<!doctype html><html lang="ko"><body><form onsubmit="return false">
<p><label>이용 시간 <select id="slot"><option>오전</option><option>오후</option><option>저녁</option></select></label></p>
<p><label>이용 날짜 <select id="day"><option>11월 20일</option><option>11월 21일</option><option>11월 22일</option></select></label></p>
<p><label>이용 날짜2 <select id="day2"><option>11월 20일</option><option>11월 21일</option><option selected>11월 22일</option></select></label></p>
<p><label>Time <select id="time"><option>10:00</option><option>14:00</option><option>18:00</option></select></label></p>
<p><label>Date <select id="date"><option>Mon 17 Nov</option><option>Tue 18 Nov</option></select></label></p>
<p><label>Pickup branch <select id="branch"><option>Central</option><option>Eastside</option><option>Westside branch</option></select></label></p>
<p><label>Room <select id="room"><option>Choose</option><option>Room A+</option><option>Room A</option><option>Room B</option></select></label></p>
<p><label>받는 방법 <select id="recv"><option>우편</option><option value="v1">방문 수령</option><option value="v2">방문 수령</option></select></label></p>
<p><label>시설 <select id="fac"><option>선택하세요</option><option disabled>체육관</option><option>체육관 B</option><option disabled>강당</option><option>회의실</option></select></label></p>
<p><label>여러 개 <select id="multi" multiple size="3"><option>가</option><option>나</option><option>다</option></select></label></p>
<p><label>방문일 <input id="visit" type="date"></label></p>
<p><label>인원 <input id="num" type="number"></label></p>
<p><label>도서관 지점 <input id="dl" list="brs"></label><datalist id="brs"><option>중앙관</option><option>동부관</option></datalist></p>
<fieldset><legend>받는 곳</legend><label><input type="radio" name="r" value="a"> 집</label><label><input type="radio" name="r" value="b"> 회사</label></fieldset>
<p><label><input id="sms" type="checkbox" checked> 문자 알림</label> <label><input id="mail" type="checkbox"> 전자우편 알림</label>
   <label><input id="ad" type="checkbox" checked> 광고 수신</label></p>
<p><span id="push" role="checkbox" aria-checked="true" tabindex="0">푸시 알림</span>
   <span id="night" role="switch" aria-checked="true" tabindex="0">야간 모드</span></p>
<p><label>상세 내용 <textarea id="body"></textarea></label></p>
<p><label>첨부 파일 <input id="file" type="file"></label></p>
<p><label>시각 <input id="clock" type="time"></label></p>
</form>
<script>for (const e of document.querySelectorAll('[role=checkbox],[role=switch]'))
  e.addEventListener('click', () => e.setAttribute('aria-checked', e.getAttribute('aria-checked') === 'true' ? 'false' : 'true'));
window.log = [];
for (const t of ['change', 'input']) document.addEventListener(t, e => log.push([e.target.id || e.target.name, t, e.isTrusted, e.target.value]), true);
</script></body></html>"""

INPUTS = {"^이용 시간$": "저녁", "^이용 날짜$": "11월 21일", "^이용 날짜2$": "11월 21일", "^Time$": "18:00", "^Date$": "Tue 18 Nov",
          "^Pickup branch$": "Westside", "^Room$": "Room A", "^받는 방법$": "방문 수령", "^시설$": "강당", "^여러 개$": "다",
          "^방문일$": "2026-11-21", "^도서관 지점$": "동부관", "^문자 알림$": "켜기", "^전자우편 알림$": "켜기",
          "^상세 내용$": "새솔시 중앙로 12 앞 보도블록 파손", "^시각$": "14:30", "^푸시 알림$": "켜기", "^야간 모드$": "끄기"}

# change에 페이지를 다시 읽는 select(정렬 고르기 같은 것): 타자 선택 중간 change에서 문서가 바뀜
NAV_PAGE = """<label>정렬 <select id="sort" onchange="location.reload()"><option>추천순</option><option>낮은 가격순</option>
<option>높은 가격순</option></select></label>"""
