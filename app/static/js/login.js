document.addEventListener("DOMContentLoaded", function () {
  const toggleBtn = document.getElementById("togglePwd");
  const pwd = document.getElementById("pwdInput");
  const icon = document.getElementById("eyeIcon");

  if (!toggleBtn || !pwd || !icon) {
    return;
  }

  toggleBtn.addEventListener("click", function () {
    const isPassword = pwd.type === "password";
    pwd.type = isPassword ? "text" : "password";
    icon.className = isPassword ? "bi bi-eye-slash" : "bi bi-eye";
  });
});
