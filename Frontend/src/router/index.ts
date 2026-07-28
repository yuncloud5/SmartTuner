import { createRouter, createWebHistory } from 'vue-router'
import Tuner from '@/views/Tuner.vue'

const routes = [
  {
    path: '/',
    name: 'Tuner',
    component: Tuner
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

export default router