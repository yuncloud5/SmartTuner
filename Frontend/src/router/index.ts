import { createRouter, createWebHistory } from 'vue-router'
import Tuner from '@/views/Tuner.vue'
import Piano from '@/views/Piano.vue'
import Chord from '@/views/Chord.vue'

const routes = [
  {
    path: '/',
    name: 'Tuner',
    component: Tuner
  },
  {
    path: '/piano',
    name: 'Piano',
    component: Piano
  },
  {
    path: '/chord',
    name: 'Chord',
    component: Chord
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

export default router
