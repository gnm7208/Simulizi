// Small helpers shared by the page and the recording booth.

/** Make an element: h('button', { class: 'button', onclick }, 'Save'). Text is always text, never HTML. */
export function h(tag, props = {}, ...children) {
  const element = document.createElement(tag)
  for (const [name, value] of Object.entries(props ?? {})) {
    if (value === undefined || value === null || value === false) continue
    if (name.startsWith('on')) element.addEventListener(name.slice(2), value)
    else if (name === 'class') element.className = value
    else if (name === 'value' || name === 'checked' || name === 'muted') element[name] = value
    else element.setAttribute(name, value === true ? '' : value)
  }
  element.append(...children.flat().filter((child) => child !== undefined && child !== null && child !== false))
  return element
}

export async function ask(path, { method = 'GET', body, file } = {}) {
  let answer
  try {
    answer = await fetch(`/api${path}`, {
      method,
      headers: { 'X-Simulizi': '1', ...(body && { 'Content-Type': 'application/json' }) },
      body: file ?? (body && JSON.stringify(body)),
    })
  } catch {
    throw new Error('Simulizi is not answering. Check that it is still running in the terminal.')
  }
  const found = await answer.json().catch(() => ({}))
  if (!answer.ok) throw new Error(found.error ?? 'Something went wrong. Try again.')
  return found
}

let hiding
export function toast(text, bad = false) {
  const box = document.querySelector('#toast')
  box.textContent = text
  box.classList.toggle('bad', bad)
  box.hidden = false
  clearTimeout(hiding)
  hiding = setTimeout(() => { box.hidden = true }, bad ? 9000 : 3500)
}

export const clock = (seconds) => {
  const whole = Math.round(seconds)
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`
}
export const count = (number, one, many = `${one}s`) => `${number} ${number === 1 ? one : many}`

/** Ask before something that cannot be taken back at once. */
export function confirmBox(title, text, yes) {
  return new Promise((resolve) => {
    const box = h('dialog', { 'aria-labelledby': 'confirm-title', onclose: () => { resolve(box.returnValue === 'yes'); box.remove() } },
      h('form', { method: 'dialog', class: 'booth' },
        h('h2', { id: 'confirm-title' }, title), h('p', {}, text),
        h('div', { class: 'row' }, h('button', { class: 'button', value: 'no', autofocus: true }, 'Cancel'), h('button', { class: 'button danger', value: 'yes' }, yes))))
    document.body.append(box)
    box.showModal()
  })
}
