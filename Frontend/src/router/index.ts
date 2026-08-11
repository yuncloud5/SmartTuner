import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  {
    path: '/',
    name: 'Tuner',
    component: () => import('@/views/Tuner.vue')
  },
  {
    path: '/piano',
    name: 'Piano',
    component: () => import('@/views/Piano.vue')
  },
  {
    path: '/chord',
    name: 'Chord',
    component: () => import('@/views/Chord.vue')
  },
  {
    path: '/practice',
    name: 'Practice',
    component: () => import('@/views/Practice.vue')
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

export default router
