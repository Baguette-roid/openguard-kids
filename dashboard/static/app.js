// Lịch tuần: giữ chuột và kéo để tô nhiều ô. Cảm ứng và bàn phím dùng checkbox gốc (chạm / phím cách).
const sched = document.getElementById("sched");
if (sched) {
  let paint = null; // trạng thái đang tô: true = được dùng, false = khóa
  sched.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "mouse" && e.target.matches("input")) paint = !e.target.checked;
  });
  sched.addEventListener("pointerover", (e) => {
    if (paint !== null && e.target.matches("input")) e.target.checked = paint;
  });
  addEventListener("pointerup", () => (paint = null));
}

// Đếm ngược hạn của mã ghép đôi.
const ttl = document.getElementById("ttl");
if (ttl) {
  let sec = +ttl.dataset.sec;
  const tick = () => {
    ttl.textContent = sec > 0
      ? `${String(Math.floor(sec / 60)).padStart(2, "0")}:${String(sec % 60).padStart(2, "0")}`
      : "0:00 (đã hết hạn, hãy tạo mã mới)";
    if (sec-- > 0) setTimeout(tick, 1000);
  };
  tick();
}
