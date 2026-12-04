// Copy buttons and confirmation prompts. Works without HTTPS too (ZimaOS on the LAN usually runs over plain http).
document.addEventListener('click', function (event) {
  var copy = event.target.closest('[data-copy]');
  if (copy) {
    var field = document.getElementById(copy.getAttribute('data-copy'));
    field.focus();
    field.select();
    var done = false;
    try { done = document.execCommand('copy'); } catch (e) { done = false; }
    if (!done && navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(field.value);
      done = true;
    }
    copy.textContent = done ? 'Kopiert' : 'Markiert, jetzt Strg+C';
    setTimeout(function () { copy.textContent = 'Kopieren'; }, 2000);
    return;
  }
  var ask = event.target.closest('[data-confirm]');
  if (ask && !window.confirm(ask.getAttribute('data-confirm'))) {
    event.preventDefault();
  }
});
