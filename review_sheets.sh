#!/bin/bash
# review_sheets.sh DIR  -> DIR/_review/sheet_01.jpg ... (6 clips per sheet, 3 frames per clip, row order = clip order)
KB="$(cd "$(dirname "$0")" && pwd)/lib/kashbot.sh"
kb() { [ -f "$KB" ] && ( bash "$KB" "Clip Reviewer" "Builds contact sheets of the cut clips (three frames per clip, six clips per sheet) so you can look through them quickly and sort the keepers." "$@" >/dev/null 2>&1 & ) || true; }  # kashbots
kb working "Building review sheets" "Started on $(basename "$1")"
D="${1:?folder with clips}"; OUT="$D/_review"; mkdir -p "$OUT"; rm -f "$OUT"/row_*.jpg "$OUT"/sheet_*.jpg "$OUT/_index.txt.tmp"
FF=$(command -v ffmpeg) || { echo "ffmpeg not found"; exit 1; }
n=0
for f in "$D"/*.mp4; do
  [ -f "$f" ] || continue
  n=$((n+1)); dur=$("$FF" -i "$f" 2>&1 | sed -n 's/.*Duration: \([0-9:.]*\).*/\1/p' | awk -F: '{print $1*3600+$2*60+$3}')
  [ -z "$dur" ] && dur=45
  rf="$OUT/row_$(printf %03d $n).jpg"
  for p in 20 50 80; do "$FF" -loglevel error -y -ss "$(echo "$dur $p" | awk '{print $1*$2/100}')" -i "$f" -frames:v 1 -vf scale=426:240 "$OUT/p$p.jpg"; done
  "$FF" -loglevel error -y -i "$OUT/p20.jpg" -i "$OUT/p50.jpg" -i "$OUT/p80.jpg" -filter_complex "[0][1][2]hstack=inputs=3" "$rf"
  echo "$n $(basename "$f")" >> "$OUT/_index.txt.tmp"
done
rm -f "$OUT"/p20.jpg "$OUT"/p50.jpg "$OUT"/p80.jpg
mv "$OUT/_index.txt.tmp" "$OUT/_index.txt" 2>/dev/null
s=0; i=1
while [ "$i" -le "$n" ]; do
  s=$((s+1)); ins=(); c=0
  for k in 0 1 2 3 4 5; do j=$((i+k)); r="$OUT/row_$(printf %03d $j).jpg"; [ -f "$r" ] && { ins+=(-i "$r"); c=$((c+1)); }; done
  if [ "$c" -gt 1 ]; then "$FF" -loglevel error -y "${ins[@]}" -filter_complex "vstack=inputs=$c" "$OUT/sheet_$(printf %02d $s).jpg"; else cp "$OUT/row_$(printf %03d $i).jpg" "$OUT/sheet_$(printf %02d $s).jpg"; fi
  i=$((i+6))
done
rm -f "$OUT"/row_*.jpg
echo "review sheets: $n clips -> $s sheets in $OUT"
kb idle "Built $n clips into $s sheets" "$n clips -> $s sheets in $(basename "$(dirname "$OUT")")"  # kashbots
