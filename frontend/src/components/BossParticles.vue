<script setup>
/*
 * Ambient gold dust behind the reader pages.
 *
 * Three depths of points drift slowly upward like dust in lamplight and
 * twinkle; a handful of four-point sparkles turn as they go. Depth drives
 * everything: nearer points are larger, brighter, faster, and shift more
 * when the reader scrolls or moves the pointer, which gives the page a
 * sense of space without asking for attention.
 *
 * Colour and strength come from the theme tokens (--boss-accent-rgb,
 * --boss-particle-alpha), so every theme gets particles that suit it.
 *
 * Kept cheap on purpose: one fixed canvas, no library, capped point count,
 * paused when the tab is hidden, a single still frame for reduced motion.
 */
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useReaderThemeStore } from '../stores/readerTheme'

const theme = useReaderThemeStore()
const canvas = ref(null)

let ctx, raf = 0, w = 0, h = 0, dpr = 1, t = 0
let dots = [], sparks = []
let rgb = '212,164,55', strength = 1
const pointer = { x: 0, y: 0, tx: 0, ty: 0 }
let scrollY = 0
const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches

const rand = (a, b) => a + Math.random() * (b - a)

function readColour() {
  const s = getComputedStyle(document.documentElement)
  rgb = s.getPropertyValue('--boss-accent-rgb').trim() || rgb
  strength = parseFloat(s.getPropertyValue('--boss-particle-alpha')) || 1
}

function seed() {
  const area = w * h
  const n = Math.min(w < 700 ? 40 : 85, Math.round(area / 13000))
  dots = Array.from({ length: n }, () => {
    const z = Math.random() < .55 ? .35 : Math.random() < .75 ? .65 : 1   // depth
    return {
      x: rand(0, w), y: rand(0, h), z,
      r: z * rand(.8, 1.8),
      vy: -z * rand(.04, .14), sway: rand(0, Math.PI * 2),
      tw: rand(0, Math.PI * 2), tws: rand(.008, .025),
    }
  })
  sparks = Array.from({ length: w < 700 ? 4 : 8 }, () => ({
    x: rand(0, w), y: rand(0, h), z: rand(.6, 1),
    s: rand(3.5, 6), rot: rand(0, Math.PI), vr: rand(-.004, .004),
    vy: -rand(.03, .08), tw: rand(0, Math.PI * 2), tws: rand(.006, .016),
  }))
}

function resize() {
  dpr = Math.min(window.devicePixelRatio || 1, 2)
  w = window.innerWidth; h = window.innerHeight
  canvas.value.width = Math.round(w * dpr)
  canvas.value.height = Math.round(h * dpr)
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  seed()
  draw()
}

// Parallax: nearer layers move further with scroll and pointer.
function offset(z) {
  return {
    ox: pointer.x * z * 14,
    oy: pointer.y * z * 10 - ((scrollY * z * .12) % h),
  }
}
const wrap = (v, max) => ((v % max) + max) % max

function sparkle(x, y, size, rot, a) {
  ctx.save()
  ctx.translate(x, y); ctx.rotate(rot)
  ctx.strokeStyle = `rgba(${rgb},${a})`
  ctx.lineWidth = 1
  ctx.lineCap = 'round'
  ctx.beginPath()
  ctx.moveTo(-size, 0); ctx.lineTo(size, 0)
  ctx.moveTo(0, -size); ctx.lineTo(0, size)
  ctx.stroke()
  // soft core
  const g = ctx.createRadialGradient(0, 0, 0, 0, 0, size * 1.6)
  g.addColorStop(0, `rgba(${rgb},${a * .35})`)
  g.addColorStop(1, `rgba(${rgb},0)`)
  ctx.fillStyle = g
  ctx.beginPath(); ctx.arc(0, 0, size * 1.6, 0, Math.PI * 2); ctx.fill()
  ctx.restore()
}

function draw() {
  ctx.clearRect(0, 0, w, h)

  for (const d of dots) {
    const { ox, oy } = offset(d.z)
    const x = wrap(d.x + ox + Math.sin(d.sway + t * .004) * 6 * d.z, w)
    const y = wrap(d.y + oy, h)
    const a = (.35 + .6 * (.5 + .5 * Math.sin(d.tw))) * (.4 + .6 * d.z) * strength
    ctx.fillStyle = `rgba(${rgb},${a})`
    ctx.beginPath(); ctx.arc(x, y, d.r, 0, Math.PI * 2); ctx.fill()
  }

  for (const s of sparks) {
    const { ox, oy } = offset(s.z)
    const x = wrap(s.x + ox, w), y = wrap(s.y + oy, h)
    const a = (.2 + .7 * Math.max(0, Math.sin(s.tw))) * strength
    sparkle(x, y, s.s * (.7 + .3 * Math.sin(s.tw)), s.rot, a)
  }
}

function step() {
  t++
  // ease the pointer so parallax glides rather than jumps
  pointer.x += (pointer.tx - pointer.x) * .04
  pointer.y += (pointer.ty - pointer.y) * .04
  for (const d of dots) { d.y += d.vy; d.tw += d.tws }
  for (const s of sparks) { s.y += s.vy; s.rot += s.vr; s.tw += s.tws }
  draw()
  raf = requestAnimationFrame(step)
}

function start() { if (!still && !raf) raf = requestAnimationFrame(step) }
function stop() { cancelAnimationFrame(raf); raf = 0 }
function onVisibility() { document.hidden ? stop() : start() }
function onMove(e) {
  pointer.tx = (e.clientX / w - .5) * -2
  pointer.ty = (e.clientY / h - .5) * -2
}
function onScroll() { scrollY = window.scrollY; if (still) draw() }

// A new theme brings new colours; read them once it has been applied.
watch(() => theme.id, () => requestAnimationFrame(() => { readColour(); draw() }))

onMounted(() => {
  ctx = canvas.value.getContext('2d')
  readColour()
  resize()
  window.addEventListener('resize', resize)
  window.addEventListener('scroll', onScroll, { passive: true })
  window.addEventListener('pointermove', onMove, { passive: true })
  document.addEventListener('visibilitychange', onVisibility)
  start()
})

onBeforeUnmount(() => {
  stop()
  window.removeEventListener('resize', resize)
  window.removeEventListener('scroll', onScroll)
  window.removeEventListener('pointermove', onMove)
  document.removeEventListener('visibilitychange', onVisibility)
})
</script>

<template>
  <canvas ref="canvas" class="particles" aria-hidden="true"></canvas>
</template>

<style scoped>
.particles { position: fixed; inset: 0; width: 100vw; height: 100vh;
             pointer-events: none; z-index: 0; display: block; }
</style>
