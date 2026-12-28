(function () {
  try {
    var saved = localStorage.getItem('knowdesk_theme');
    if (saved === 'dark') {
      document.documentElement.classList.add('dark');
      document.documentElement.style.colorScheme = 'dark';
    } else {
      document.documentElement.style.colorScheme = 'light';
    }
  } catch (e) {
    // Bỏ qua nếu trình duyệt chặn truy cập localStorage
  }
})();
