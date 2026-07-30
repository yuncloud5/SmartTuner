import { createRouter, createWebHistory } from 'vue-router'
import Tuner from '@/views/Tuner.vue'
import Piano from '@/views/Piano.vue'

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
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

export default router
