// The second look. It is put on before the page is drawn, so the classic one does not flash by first.
(() => {
  const root = document.documentElement
  const key = 'simulizi-look'
  const wear = (second) => { if (second) root.dataset.look = 'pinboard'; else delete root.dataset.look }
  try { wear(localStorage.getItem(key) === 'pinboard') } catch { /* Storage is off, so the choice lasts until the page is closed. */ }

  addEventListener('DOMContentLoaded', () => {
    const button = document.querySelector('#look')
    const name = () => { button.textContent = root.dataset.look ? 'Classic look' : 'Pinboard look' }
    button.addEventListener('click', () => {
      wear(!root.dataset.look)
      try { localStorage.setItem(key, root.dataset.look ?? 'classic') } catch { /* As above. */ }
      name()
    })
    name()
    button.hidden = false
  })
})()
