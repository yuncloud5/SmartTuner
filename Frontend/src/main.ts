import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { ElAlert, ElButton } from 'element-plus'
import 'element-plus/es/components/base/style/css'
import 'element-plus/es/components/button/style/css'
import 'element-plus/es/components/alert/style/css'
import router from './router'
import App from './App.vue'

const app = createApp(App)
const pinia = createPinia()

app.use(pinia)
app.use(router)
// Only the two components present in templates are registered. Importing the
// complete Element Plus plugin previously pulled every component into entry JS.
app.component('ElButton', ElButton)
app.component('ElAlert', ElAlert)
app.mount('#app')
