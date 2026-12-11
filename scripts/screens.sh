#!/bin/bash
# Screenshot every slide of wrapped.html at phone size, for a visual check.
# usage: screens.sh [FOLDER]  -> FOLDER/qa/slide-NN.png (the slide is the left 390px of each image)
# Motion is switched off (reduced motion) so each shot shows the slide's finished state.
DIR="${1:-.}"
CH=""
for c in "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" google-chrome chromium chromium-browser; do
  command -v "$c" >/dev/null 2>&1 || [ -x "$c" ] && { CH="$c"; break; }
done
[ -z "$CH" ] && { echo "Needs Google Chrome or Chromium for headless screenshots."; exit 1; }
mkdir -p "$DIR/qa"
N=$(grep -o 'class="slide ' "$DIR/wrapped.html" | wc -l | tr -d ' ')
for ((i=0;i<N;i++)); do
  # Headless Chrome won't make a window narrower than ~500px, so the stage is pinned to 390x844 instead.
  sed "s#</body>#<style>body{place-items:start!important}\#stage{width:390px!important;height:844px!important;border-radius:0!important}</style><script>addEventListener('load',()=>setTimeout(()=>{const t=document.getElementById('track');t.style.scrollSnapType='none';t.scrollLeft=$i*t.clientWidth;},300))</script></body>#" "$DIR/wrapped.html" > "$DIR/qa/page.html"
  "$CH" --headless=new --disable-gpu --hide-scrollbars --force-prefers-reduced-motion --virtual-time-budget=4000 \
    --window-size=600,844 --screenshot="$(cd "$DIR" && pwd)/qa/slide-$(printf %02d $((i+1))).png" "file://$(cd "$DIR" && pwd)/qa/page.html" >/dev/null 2>&1
done
rm -f "$DIR/qa/page.html"
echo "$N screenshots in $DIR/qa/"
