import { createRouter, createWebHistory } from 'vue-router'

export const routes = [
  {
    //调音页
    path: '/',
    name: 'Tuner',
    component: () => import('@/views/Tuner.vue')
  },
  {
    //钢琴页
    path: '/piano',
    name: 'Piano',
    component: () => import('@/views/Piano.vue')
  },
  {
    //和弦页
    path: '/chord',
    name: 'Chord',
    component: () => import('@/views/Chord.vue')
  },
  {
    // 吉他和弦练习页面
    path: '/practice/guitar',
    name: 'GuitarPractice',
    component: () => import('@/views/Practice.vue')
  },
  {
    // 钢琴练习页
    path: '/practice/piano',
    alias: '/practice/piano-practice',
    name: 'PianoPractice',
    component: () => import('@/views/PianoPractice.vue')
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

export default router
