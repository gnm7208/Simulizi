import { openBooth } from './booth.js'
import { ask, clock, confirmBox, count, h, toast } from './tools.js'

const app = document.querySelector('#app')
const MOVES = { in: 'Move in', out: 'Move out', left: 'Pan left', right: 'Pan right', up: 'Pan up', down: 'Pan down', still: 'Hold still' }
const SHAPES = { tall: 'Tall, for TikTok and Shorts', wide: 'Wide, for YouTube', square: 'Square' }
const CAPTIONS = { low: 'Near the bottom', middle: 'In the middle', off: 'None' }

const options = (all, chosen) => Object.entries(all).map(([value, name]) => h('option', { value, selected: value === chosen }, name))
const field = (name, control, hint) => h('label', { class: 'field' }, name, control, hint && h('span', { class: 'soft small' }, hint))
const fileButton = (name, accept, chosen, props = {}) =>
  h('label', { class: 'button file', ...props }, name, h('input', { type: 'file', accept, onchange: ({ target }) => { const [file] = target.files; target.value = ''; if (file) void chosen(file) } }))
const brand = () => h('a', { class: 'brand', href: '#' }, h('img', { src: '/icon.svg', alt: '' }), 'Simulizi')
const PICTURES = '.png,.jpg,.jpeg,.webp,.mp4,.mov,.mkv,.webm,.m4v'
const SOUNDS = '.wav,.mp3,.m4a,.ogg,.opus,.flac,.aac,.webm'

/** Run something the person asked for, and say what went wrong if it did. */
const attempt = async (work) => {
  try {
    return await work()
  } catch (error) {
    toast(error.message, true)
    return undefined
  }
}

// ---------------------------------------------------------------- All stories

async function home() {
  document.title = 'Simulizi'
  const found = await attempt(() => ask('/stories'))
  const script = h('textarea', { name: 'script', required: true, placeholder: 'Once, on the plains by the lake, there lived a man no spear could pierce.\n\nLeave an empty line to start a new scene.' })
  const title = h('input', { type: 'text', name: 'title', maxlength: 80, autocomplete: 'off' })
  const form = h('form', {
    class: 'new',
    onsubmit: (event) => {
      event.preventDefault()
      void attempt(async () => {
        const { slug } = await ask('/stories', { method: 'POST', body: { title: title.value, script: script.value } })
        location.hash = slug
      })
    },
  },
  field('The story', script, 'A markdown storyboard with a Narration column works too. Its times, picture notes and on-screen text come along.'),
  field('Title', title, 'Leave it empty to use the heading in the script.'),
  h('div', { class: 'row' }, h('button', { class: 'button main' }, 'Make the storyboard'), fileButton('Open a text file', '.txt,.md', async (file) => { script.value = await file.text(); script.focus() })))

  app.replaceChildren(h('main', { class: 'wide home' }, brand(),
    h('h1', {}, 'Write it, say it, and make it a film'),
    h('p', { class: 'soft' }, 'Paste a story. Each part becomes a scene with a picture, your voice and captions that follow it. Everything stays on this computer.'),
    found?.stories.length ? [
      h('h2', {}, 'Your stories'),
      h('ul', { class: 'stories' }, found.stories.map((story) => h('li', {}, h('a', { href: `#${story.slug}` },
        story.cover ? cover(story.slug, story.cover) : h('span', { class: 'blank' }),
        h('div', {}, h('strong', {}, story.title), h('span', { class: 'soft small' }, `${count(story.scenes, 'scene')}, ${clock(story.seconds)}`, h('br'), story.film ? 'Film made' : story.voiced ? `${story.voiced} of ${story.scenes} recorded` : 'Not recorded yet')))))),
      h('h2', {}, 'A new story'),
    ] : null,
    h('div', { class: 'narrow' }, form)))
}

const when = (scene) => `${clock(scene.starts ?? 0)}\n${(scene.length ?? 0).toFixed(1)}\u00a0s`
const isFilm = (name) => /\.(mp4|mov|mkv|webm|m4v)$/.test(name)
const cover = (slug, name) => (isFilm(name) ? h('video', { src: `/api/stories/${slug}/files/${name}#t=0.5`, muted: true, preload: 'metadata' }) : h('img', { src: `/api/stories/${slug}/files/${name}`, alt: '', loading: 'lazy' }))

// ---------------------------------------------------------------- One story

let story
let past = []
let saving = Promise.resolve()
let timer
let unsaved = false
let watching

/** What is worked out by the server, copied onto the scenes without touching what is being typed. */
function learn(view) {
  story.version = view.version
  story.seconds = view.seconds
  story.film = view.film
  const known = new Map(view.scenes.map((scene) => [scene.id, scene]))
  for (const scene of story.scenes) {
    const { starts, length, film } = known.get(scene.id) ?? {}
    Object.assign(scene, { starts, length, film: film ?? isFilm(scene.picture) })
  }
  for (const [index, scene] of story.scenes.entries()) {
    const label = document.querySelector(`[data-time="${scene.id}"]`)
    if (label) label.textContent = when(scene)
    if (label) label.previousSibling.textContent = String(index + 1)
  }
  tell()
}

function send() {
  clearTimeout(timer)
  if (!unsaved) return saving
  unsaved = false
  const { slug } = story
  // One save at a time, in order, so an older one never lands on top of a newer one.
  saving = saving.then(async () => {
    if (story?.slug !== slug) return
    learn(await ask(`/stories/${slug}`, { method: 'PUT', body: story }))
  }).catch((error) => {
    unsaved = true
    toast(`Not saved. ${error.message}`, true)
  })
  return saving
}
function changed(wait = 700) {
  unsaved = true
  clearTimeout(timer)
  timer = setTimeout(send, wait)
}
const remember = () => { past = [...past.slice(-30), structuredClone(story.scenes)] }
/** Change the list of scenes, or anything the page has to be drawn again for. */
function rework(change) {
  remember()
  change()
  draw()
  changed(0)
}

const upload = (file, use) => ask(`/stories/${story.slug}/files?use=${use}&name=${encodeURIComponent(file.name)}`, { method: 'POST', file })
const setPicture = (scene, file) => attempt(async () => {
  toast(`Adding ${file.name}`)
  const added = await upload(file, 'picture')
  // The times in a script belong to a whole film. A picture chosen for one scene is used from its start.
  rework(() => Object.assign(scene, { picture: added.name, from: null, to: null, film: isFilm(added.name) }))
  toast('Picture added.')
})
const setVoice = async (scene, file) => {
  const added = await upload(file, 'voice')
  rework(() => { scene.voice = added.name })
}

function split(scene, box) {
  const at = box.selectionStart
  const [before, after] = [scene.words.slice(0, at).trim(), scene.words.slice(at).trim()]
  if (!before || !after) return toast('Click in the words where the new scene should start, then press Split.')
  rework(() => {
    const index = story.scenes.indexOf(scene)
    story.scenes.splice(index + 1, 0, { ...scene, id: newId(), words: after, title: '', voice: '', seconds: null, from: null, to: null })
    Object.assign(scene, { words: before, voice: '', seconds: null })
  })
  return undefined
}
const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(4)), (byte) => byte.toString(16).padStart(2, '0')).join('')
const swap = (from, to) => rework(() => { story.scenes.splice(to, 0, ...story.scenes.splice(from, 1)) })

function sceneRow(scene, index) {
  const { slug } = story
  const last = index === story.scenes.length - 1
  const url = scene.picture && `/api/stories/${slug}/files/${scene.picture}`
  const set = (key, redraw) => ({ target }) => {
    const value = target.type === 'checkbox' ? target.checked : target.type === 'number' ? (target.value === '' ? null : Number(target.value)) : target.value
    if (redraw) rework(() => { scene[key] = value })
    else { scene[key] = value; changed() }
  }
  const words = h('textarea', { rows: Math.min(9, Math.max(3, Math.ceil(scene.words.length / 52))), value: scene.words, maxlength: 2000, 'aria-label': `Words of scene ${index + 1}`, oninput: set('words') })

  const row = h('li', {
    class: 'scene',
    id: scene.id,
    ondragover: (event) => { if (event.dataTransfer.types.includes('Files')) { event.preventDefault(); row.classList.add('drop') } },
    ondragleave: (event) => { if (!row.contains(event.relatedTarget)) row.classList.remove('drop') },
    ondrop: (event) => {
      event.preventDefault()
      row.classList.remove('drop')
      const [file] = event.dataTransfer.files
      if (file) void (file.type.startsWith('audio/') ? attempt(() => setVoice(scene, file)) : setPicture(scene, file))
    },
  },
  h('div', { class: 'number' }, h('span', {}, String(index + 1)), h('small', { 'data-time': scene.id }, when(scene))),
  h('div', { class: 'shot' },
    h('div', { class: `frame ${story.shape} ${scene.fit}` },
      url ? (scene.film ? h('video', { src: `${url}#t=${(scene.from ?? 0) + 0.3}`, muted: true, preload: 'metadata', 'aria-label': `Film of scene ${index + 1}` }) : h('img', { src: url, alt: scene.note || `Picture of scene ${index + 1}`, loading: 'lazy' })) : h('p', {}, scene.note || 'No picture yet'),
      scene.title && h('b', { 'aria-hidden': 'true' }, scene.title)),
    fileButton(url ? 'Change picture' : 'Add a picture', PICTURES, (file) => setPicture(scene, file)),
    url && !scene.film && h('select', { 'aria-label': `Camera in scene ${index + 1}`, onchange: set('move') }, options(MOVES, scene.move)),
    url && h('select', { 'aria-label': `Fit of scene ${index + 1}`, onchange: set('fit', true) }, options({ fill: 'Fill the frame', whole: 'Show all of it' }, scene.fit))),
  h('div', { class: 'says' }, words,
    h('div', { class: 'voice' },
      scene.voice ? h('audio', { controls: true, preload: 'none', src: `/api/stories/${slug}/files/${scene.voice}`, 'aria-label': `Voice of scene ${index + 1}` }) : null,
      h('button', { type: 'button', class: 'button rec', disabled: !scene.words.trim(), onclick: () => record(index) }, scene.voice ? 'Record again' : 'Record'),
      !scene.voice && fileButton('Use a recording', SOUNDS, (file) => attempt(() => setVoice(scene, file))),
      scene.voice && h('button', { type: 'button', class: 'button plain', onclick: () => rework(() => { scene.voice = '' }) }, 'Take it off')),
    h('details', {}, h('summary', {}, 'More for this scene'),
      h('div', { class: 'options' },
        field('Words on the picture', h('input', { type: 'text', value: scene.title, maxlength: 80, onchange: set('title', true) })),
        field(scene.voice ? 'At least this long (seconds)' : 'Length (seconds)', h('input', { type: 'number', min: 1, max: 120, step: 0.1, value: scene.seconds ?? '', placeholder: scene.voice ? 'As long as the voice' : 'Time to read it', onchange: set('seconds') })),
        scene.film && h('div', { class: 'pair' },
          field('From (seconds)', h('input', { type: 'number', min: 0, step: 0.1, value: scene.from ?? '', onchange: set('from') })),
          field('To (seconds)', h('input', { type: 'number', min: 0, step: 0.1, value: scene.to ?? '', onchange: set('to') }))),
        scene.film && h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: scene.own_sound, onchange: set('own_sound') }), 'Keep the film’s own sound')),
      field('Note about the picture', h('input', { type: 'text', value: scene.note, maxlength: 600, onchange: set('note', true) }))),
    h('div', { class: 'row tools small' },
      h('button', { type: 'button', class: 'button plain', disabled: index === 0, onclick: () => swap(index, index - 1) }, 'Move up'),
      h('button', { type: 'button', class: 'button plain', disabled: last, onclick: () => swap(index, index + 1) }, 'Move down'),
      h('button', { type: 'button', class: 'button plain', onclick: () => split(scene, words) }, 'Split'),
      h('button', { type: 'button', class: 'button plain', disabled: last, onclick: () => rework(() => { const [next] = story.scenes.splice(index + 1, 1); Object.assign(scene, { words: `${scene.words.trim()} ${next.words.trim()}`.trim(), voice: '', seconds: null, picture: scene.picture || next.picture, film: scene.picture ? scene.film : next.film, to: scene.to && next.to ? next.to : scene.to }) }) }, 'Join with next'),
      h('button', { type: 'button', class: 'button plain danger', onclick: () => { rework(() => story.scenes.splice(index, 1)); toast(`Scene ${index + 1} removed. Press Undo to bring it back.`) } }, 'Remove'))))
  return row
}

async function record(first) {
  await send()
  const lines = story.scenes.filter(({ words }) => words.trim())
  await openBooth(lines, Math.max(0, lines.indexOf(story.scenes[first])), (scene, file) => setVoice(story.scenes.find(({ id }) => id === scene.id), file))
}

const summary = h('p', { class: 'soft' })
const undo = h('button', { type: 'button', class: 'button', onclick: () => {
  story.scenes = past.pop()
  draw()
  changed(0)
} }, 'Undo')
const progress = h('progress', { max: 1, value: 0, 'aria-label': 'Film progress' })
const stop = h('button', { type: 'button', class: 'button', onclick: () => attempt(() => ask(`/stories/${story.slug}/job`, { method: 'DELETE' })) }, 'Stop')
const draftButton = h('button', { type: 'button', class: 'button', onclick: () => make(true) }, 'Quick draft')
const filmButton = h('button', { type: 'button', class: 'button main', onclick: () => make(false) }, 'Make the film')
const bar = h('div', { class: 'bar' }, h('div', {}, summary, h('span', { class: 'push' }), undo, progress, stop, draftButton, filmButton))

function tell(job) {
  if (!story) return
  const voiced = story.scenes.filter(({ voice }) => voice).length
  const spoken = story.scenes.filter(({ words }) => words.trim()).length
  const busy = job?.state === 'working' || (!job && !progress.hidden && progress.isConnected && progress.dataset.busy === 'yes')
  progress.dataset.busy = busy ? 'yes' : 'no'
  progress.hidden = stop.hidden = !busy
  draftButton.hidden = filmButton.hidden = busy
  undo.hidden = busy || past.length === 0
  if (job?.state === 'working') {
    progress.max = job.total
    progress.value = job.done
  }
  summary.textContent = busy ? (progress.value + 1 >= progress.max ? 'Joining the scenes' : `Filming, ${progress.value} of ${progress.max - 1} scenes done`) : `${clock(story.seconds ?? 0)} long. ${voiced === 0 ? 'No voice yet' : voiced >= spoken ? 'Every line is recorded' : `${voiced} of ${spoken} lines recorded`}.`
}

async function make(draft) {
  await send()
  if (unsaved) return
  const { slug } = story
  const job = await attempt(() => ask(`/stories/${slug}/job`, { method: 'POST', body: { draft } }))
  if (job) void watch(slug)
}

async function watch(slug) {
  clearTimeout(watching)
  const job = await ask(`/stories/${slug}/job`).catch((error) => ({ state: 'failed', message: error.message }))
  if (story?.slug !== slug) return
  tell(job)
  if (job.state === 'working') watching = setTimeout(() => watch(slug), 600)
  else if (job.state === 'failed') toast(job.message, true)
  else if (job.state === 'stopped') toast('Stopped.')
  else if (job.state === 'ready') {
    toast(job.draft ? 'The draft is ready.' : 'The film is ready.')
    showFilm(job.draft ? 'draft.mp4' : 'film.mp4')
  }
}

const theatre = h('section', { class: 'film', 'aria-label': 'Your film', hidden: true })
function showFilm(name, scroll = true) {
  const { slug } = story
  theatre.replaceChildren(
    h('video', { controls: true, src: `/api/stories/${slug}/${name}?at=${Date.now()}`, preload: 'metadata' }),
    h('div', { class: 'row' },
      h('p', { class: 'soft' }, name === 'draft.mp4' ? 'A small, quick copy to check the timing. Make the film for the full size.' : 'This is the full film. Changes you make now show after you make it again.'),
      h('span', { class: 'push' }),
      name === 'film.mp4' && h('a', { class: 'button main', href: `/api/stories/${slug}/film.mp4?save=1` }, 'Save the film'),
      h('a', { class: 'button', href: `/api/stories/${slug}/captions.srt` }, 'Save the captions')))
  theatre.hidden = false
  if (scroll) theatre.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' })
}

const sheet = h('ol', { class: 'sheet' })
function draw() {
  const open = new Set([...sheet.querySelectorAll('.scene:has(details[open])')].map(({ id }) => id))
  sheet.replaceChildren(...story.scenes.map(sceneRow))
  for (const id of open) sheet.querySelector(`[id="${id}"] details`)?.setAttribute('open', '')
  tell()
}

async function openStory(slug) {
  const found = await attempt(() => ask(`/stories/${slug}`))
  if (!found) {
    location.hash = ''
    return
  }
  story = found
  past = []
  unsaved = false
  theatre.hidden = true
  document.title = `${story.title} | Simulizi`
  const timed = story.scenes.some(({ to }) => to)
  const music = h('div', { class: 'row' })
  const drawMusic = () => music.replaceChildren(
    fileButton(story.music ? 'Change the music' : 'Add music', SOUNDS, (file) => attempt(async () => { story.music = (await upload(file, 'music')).name; changed(0); drawMusic() })),
    ...(story.music ? [h('button', { type: 'button', class: 'button plain', onclick: () => { story.music = ''; changed(0); drawMusic() } }, 'Take it off')] : []))
  drawMusic()

  app.replaceChildren(h('main', { class: 'wide' }, brand(),
    h('div', { class: 'top' }, h('input', { type: 'text', value: story.title, maxlength: 80, 'aria-label': 'Title', oninput: ({ target }) => { story.title = target.value; document.title = `${target.value} | Simulizi`; changed() } })),
    theatre,
    h('div', { class: 'row' },
      h('button', { type: 'button', class: 'button rec', onclick: () => record(Math.max(0, story.scenes.findIndex(({ words, voice }) => words.trim() && !voice))) }, 'Record the voice'),
      timed && fileButton('Use one film for every scene', PICTURES, (file) => attempt(async () => {
        toast(`Adding ${file.name}`)
        const added = await upload(file, 'picture')
        if (!isFilm(added.name)) throw new Error('Choose a film here. For one picture, use Add a picture in the scene.')
        rework(() => { for (const scene of story.scenes) Object.assign(scene, { picture: added.name, film: true }) })
        toast('Each scene now shows its part of the film, by the times in the script.')
      }))),
    h('details', {}, h('summary', {}, 'Shape, captions and music'),
      h('div', { class: 'options' },
        field('Shape', h('select', { onchange: ({ target }) => { story.shape = target.value; draw(); changed(0) } }, options(SHAPES, story.shape))),
        field('Captions', h('select', { onchange: ({ target }) => { story.captions = target.value; changed(0) } }, options(CAPTIONS, story.captions))),
        field('Between scenes', h('select', { onchange: ({ target }) => { story.fade = target.value === 'fade'; changed(0) } }, options({ cut: 'Cut', fade: 'Fade through black' }, story.fade ? 'fade' : 'cut'))),
        field('Music loudness', h('select', { onchange: ({ target }) => { story.music_volume = Number(target.value); changed(0) } }, options({ 0.12: 'Very soft', 0.25: 'Soft', 0.5: 'Medium', 0.9: 'Loud' }, String([0.12, 0.25, 0.5, 0.9].reduce((near, value) => (Math.abs(value - story.music_volume) < Math.abs(near - story.music_volume) ? value : near)))))),
        music)),
    sheet,
    h('div', { class: 'row add' }, h('button', { type: 'button', class: 'button', onclick: () => { rework(() => story.scenes.push({ id: newId(), words: '', title: '', note: '', picture: '', from: null, to: null, move: 'in', fit: 'fill', voice: '', seconds: null, own_sound: false })); sheet.lastElementChild.querySelector('textarea').focus() } }, 'Add a scene'),
      h('button', { type: 'button', class: 'button plain danger push', onclick: async () => {
        if (!(await confirmBox('Remove this story?', `“${story.title}” moves to the “removed” folder inside your stories folder. Nothing is erased.`, 'Remove it'))) return
        clearTimeout(timer)
        await attempt(async () => { await ask(`/stories/${story.slug}`, { method: 'DELETE' }); story = undefined; location.hash = '' })
      } }, 'Remove this story'))), bar)
  progress.dataset.busy = 'no'
  draw()
  if (story.film) showFilm('film.mp4', false)
  if ((await ask(`/stories/${slug}/job`).catch(() => ({}))).state === 'working') void watch(slug)
}

async function route() {
  if (story && unsaved) await send()
  clearTimeout(watching)
  const slug = location.hash.slice(1)
  story = undefined
  scrollTo(0, 0)
  if (/^[a-z0-9-]+$/.test(slug)) await openStory(slug)
  else await home()
}
window.addEventListener('hashchange', route)
window.addEventListener('beforeunload', (event) => { if (unsaved) { void send(); event.preventDefault() } })
// A file dropped beside a scene must not replace the page.
for (const kind of ['dragover', 'drop']) window.addEventListener(kind, (event) => event.preventDefault())
void route()
