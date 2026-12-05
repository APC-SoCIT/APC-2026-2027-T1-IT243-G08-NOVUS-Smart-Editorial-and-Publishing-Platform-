<script setup>
/*
 * One story in a list.
 *
 * Deliberately not a "card": no box, no shadow, no radius. A magazine sets
 * stories on the page, so the picture and the type carry it. `lead` lays the
 * picture beside the text for the one story a grid leads with.
 *
 * Stories without a picture get a typographic plate (the section's initial
 * in the accent colour) rather than an empty grey box.
 */
import { computed } from 'vue'
import { Lock } from 'lucide-vue-next'

const props = defineProps({
  article: { type: Object, required: true },
  lead: { type: Boolean, default: false },
})

const a = computed(() => props.article)
const when = computed(() => a.value.published_at
  ? new Date(a.value.published_at).toLocaleDateString('en-PH', { month: 'long', year: 'numeric' })
  : '')
</script>

<template>
  <router-link :to="`/read/${a.id}`" class="story" :class="{ lead }">
    <figure class="pic">
      <img v-if="a.hero_image" :src="a.hero_image" alt="" loading="lazy" />
      <span v-else class="plate" aria-hidden="true">{{ (a.category || 'B')[0] }}</span>
    </figure>

    <div class="words">
      <p class="section">
        {{ a.category || 'Feature' }}
        <span v-if="a.is_premium" class="members">
          <Lock :size="11" :stroke-width="2.2" aria-hidden="true" /> Subscribers
        </span>
      </p>
      <h3>{{ a.title }}</h3>
      <p v-if="a.excerpt" class="dek">{{ a.excerpt }}</p>
      <p class="by">{{ a.author_name }}<template v-if="when">, {{ when }}</template></p>
    </div>
  </router-link>
</template>

<style scoped>
.story { display: flex; flex-direction: column; gap: var(--s-4); color: inherit; }

.pic { margin: 0; aspect-ratio: 3 / 2; overflow: hidden; position: relative;
       background: var(--boss-surface-2); }
.pic img { width: 100%; height: 100%; object-fit: cover;
           transition: transform .9s var(--ease-out), filter .9s var(--ease-out); }
.story:hover .pic img { transform: scale(1.04); }
.plate { position: absolute; inset: 0; display: grid; place-items: center;
         font-family: var(--font-serif); font-size: clamp(4rem, 9vw, 7rem); font-style: italic;
         color: var(--boss-gold); opacity: .35;
         background: radial-gradient(120% 90% at 30% 20%, var(--boss-surface-2), var(--boss-surface)); }

.section { margin: 0 0 var(--s-2); font-family: var(--font-serif); font-style: italic;
           font-size: var(--t-md); color: var(--boss-gold);
           display: flex; align-items: center; gap: var(--s-3); }
.members { font-family: var(--font-ui); font-style: normal; font-size: 11px;
           color: var(--boss-text-faint); display: inline-flex; align-items: center; gap: 4px; }

h3 { margin: 0; font-family: var(--font-serif); font-weight: 500;
     font-size: clamp(1.35rem, 1.1rem + .8vw, 1.7rem); line-height: 1.12;
     color: var(--boss-text); text-wrap: balance;
     background: linear-gradient(currentColor, currentColor) 0 100% / 0 1px no-repeat;
     transition: background-size .5s var(--ease-out); }
/* the title underlines itself from the left on hover, like a pen stroke */
.story:hover h3 { background-size: 100% 1px; }

.dek { margin: var(--s-3) 0 0; font-size: var(--t-sm); line-height: var(--lh-body);
       color: var(--boss-text-muted); max-width: 46ch;
       display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.by { margin: var(--s-3) 0 0; font-size: var(--t-xs); color: var(--boss-text-faint); }

/* ---- lead: picture beside the words ---- */
.story.lead { display: grid; grid-template-columns: 1.35fr 1fr; gap: var(--s-6); align-items: end; }
.story.lead .pic { aspect-ratio: 4 / 3; }
.story.lead h3 { font-size: clamp(1.8rem, 1.2rem + 1.6vw, 2.6rem); line-height: 1.05; }
.story.lead .dek { -webkit-line-clamp: 4; font-size: var(--t-base); }

@media (max-width: 760px) {
  .story.lead { grid-template-columns: 1fr; gap: var(--s-4); }
}
</style>
