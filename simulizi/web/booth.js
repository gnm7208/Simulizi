// The recording booth: one line at a time, in big letters.
import { h, toast } from './tools.js'

const KINDS = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4']

/**
 * Record scenes one after another, starting at `first`.
 * `keep(scene, file)` saves a take, and is waited for before the next line shows.
 */
export async function openBooth(scenes, first, keep) {
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    toast('This browser cannot record. Use Chrome, Edge or Firefox, or add a recording from a file.', true)
    return
  }
  let stream
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: true, autoGainControl: false } })
  } catch (error) {
    toast(error.name === 'NotFoundError' ? 'No microphone was found.' : 'The microphone is blocked. Allow it for this page in the browser, then try again.', true)
    return
  }
  const sound = new AudioContext()
  const ears = sound.createAnalyser()
  ears.fftSize = 1024
  sound.createMediaStreamSource(stream).connect(ears)
  const samples = new Float32Array(ears.fftSize)
  const kind = KINDS.find((type) => MediaRecorder.isTypeSupported(type))

  let at = first
  let state = 'waiting' // waiting, live, heard, saving
  let recorder
  let take
  let loudest = 0
  let drawing

  const place = h('p', { class: 'soft', 'aria-live': 'polite' })
  const words = h('blockquote')
  const level = h('i')
  const hint = h('p', { class: 'soft', role: 'status' })
  const player = h('audio', { controls: true, hidden: true, 'aria-label': 'Your recording' })
  const main = h('button', { type: 'button', class: 'button main', onclick: () => press() })
  const again = h('button', { type: 'button', class: 'button rec', onclick: () => start() }, 'Record again')
  const skip = h('button', { type: 'button', class: 'button plain', onclick: () => go(at + 1) }, 'Skip this line')
  const back = h('button', { type: 'button', class: 'button plain', onclick: () => go(at - 1) }, 'Line before')
  const close = h('button', { type: 'button', class: 'button push', onclick: () => box.close() }, 'Close')
  const inside = h('div', { class: 'booth' }, place, words, h('div', { class: 'meter', 'aria-hidden': 'true' }, level), hint, player, h('div', { class: 'row' }, main, again, back, skip, close))
  const box = h('dialog', { 'aria-label': 'Record the voice', onclose: finish }, inside)

  function show() {
    const scene = scenes[at]
    place.textContent = `Line ${at + 1} of ${scenes.length}`
    words.textContent = scene.words
    inside.classList.toggle('live', state === 'live')
    main.textContent = { waiting: 'Record', live: 'Stop', heard: at + 1 < scenes.length ? 'Keep it, next line' : 'Keep it', saving: 'Saving' }[state]
    main.classList.toggle('rec', state === 'waiting')
    main.disabled = state === 'saving'
    again.hidden = state !== 'heard'
    player.hidden = state !== 'heard'
    back.hidden = state === 'live' || state === 'saving' || at === 0
    skip.hidden = state === 'live' || state === 'saving' || at + 1 >= scenes.length
    close.hidden = state === 'saving'
    if (state === 'waiting') hint.textContent = scene.voice ? 'This line has a recording. A new one takes its place.' : 'Press Record or the space bar, then read the line.'
    if (state === 'live') hint.textContent = 'Recording. Press Stop or the space bar when you are done.'
    if (state === 'heard') hint.textContent = loudest < 0.02 ? 'That was very quiet. Move closer to the microphone and record it again.' : loudest > 0.98 ? 'That was too loud and may crackle. Move back a little and record it again.' : 'Listen to it, then keep it or record it again.'
  }

  function start() {
    player.pause()
    const parts = []
    loudest = 0
    recorder = new MediaRecorder(stream, { ...(kind && { mimeType: kind }), audioBitsPerSecond: 160_000 })
    recorder.ondataavailable = ({ data }) => { if (data.size) parts.push(data) }
    recorder.onstop = () => {
      if (!box.open) return
      take = new Blob(parts, { type: recorder.mimeType })
      URL.revokeObjectURL(player.src)
      player.src = URL.createObjectURL(take)
      state = 'heard'
      show()
    }
    recorder.start()
    state = 'live'
    show()
  }

  async function press() {
    void sound.resume()
    if (state === 'waiting') return start()
    if (state === 'live') return recorder.stop()
    if (state !== 'heard') return
    state = 'saving'
    player.pause()
    show()
    try {
      const ending = /ogg/.test(take.type) ? 'ogg' : /mp4/.test(take.type) ? 'm4a' : 'webm'
      await keep(scenes[at], new File([take], `line-${at + 1}.${ending}`, { type: take.type }))
      if (at + 1 < scenes.length) go(at + 1)
      else box.close()
    } catch (error) {
      state = 'heard'
      show()
      hint.textContent = error.message
    }
  }

  function go(next) {
    if (next < 0 || next >= scenes.length) return
    player.pause()
    at = next
    take = undefined
    state = 'waiting'
    show()
    main.focus()
  }

  function draw() {
    ears.getFloatTimeDomainData(samples)
    const now = samples.reduce((most, sample) => Math.max(most, Math.abs(sample)), 0)
    if (state === 'live') loudest = Math.max(loudest, now)
    level.style.transform = `scaleX(${Math.min(1, Math.sqrt(now)).toFixed(3)})`
    drawing = requestAnimationFrame(draw)
  }

  function finish() {
    cancelAnimationFrame(drawing)
    if (recorder?.state === 'recording') recorder.stop()
    for (const track of stream.getTracks()) track.stop()
    void sound.close()
    URL.revokeObjectURL(player.src)
    box.remove()
  }

  box.addEventListener('keydown', (event) => {
    // On a button the space bar already presses it. Anywhere else it presses the main one.
    if (event.code === 'Space' && !event.repeat && !(event.target instanceof HTMLButtonElement) && !(event.target instanceof HTMLAudioElement)) {
      event.preventDefault()
      void press()
    }
  })
  document.body.append(box)
  show()
  box.showModal()
  main.focus()
  draw()
}
