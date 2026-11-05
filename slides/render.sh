#!/bin/bash
# midterm.pptx -> slides/render/midterm.pdf + slide-NN.png (LibreOffice + pdftoppm). 없으면 건너뜀.
# 이 맥의 headless LibreOffice는 시스템 글꼴을 못 봐서(한글이 빠짐) 임시 프로필의 user/fonts에 글꼴을 복사해서 쓴다.
set -e
cd "$(dirname "$0")"
if ! command -v soffice >/dev/null || ! command -v pdftoppm >/dev/null; then
  echo "soffice 또는 pdftoppm 없음: 렌더링 건너뜀"; exit 0
fi
PROFILE=$(mktemp -d)
mkdir -p "$PROFILE/user/fonts"
cp /System/Library/Fonts/AppleSDGothicNeo.ttc "$PROFILE/user/fonts/" 2>/dev/null || echo "Apple SD Gothic Neo 없음: 한글이 다른 글꼴로 나올 수 있음"
rm -rf render && mkdir -p render
soffice -env:UserInstallation="file://$PROFILE" --headless --convert-to pdf --outdir render midterm.pptx >/dev/null
rm -rf "$PROFILE"
pdftoppm -png -r "${DPI:-60}" render/midterm.pdf render/slide
pdffonts render/midterm.pdf | awk 'NR>2{sub(/^[A-Z]+\+/,"",$1); print $1}' | sort -u | tr '\n' ' '; echo
ls render | wc -l | xargs echo "files:"
