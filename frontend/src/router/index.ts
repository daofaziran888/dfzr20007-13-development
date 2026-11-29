import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import ContactConsoleView from '@/views/ContactConsoleView.vue'
import RectifyContactView from '@/views/RectifyContactView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/contact-console', name: 'contact-console', component: ContactConsoleView },
    { path: '/rectify-contact', name: 'rectify-contact', component: RectifyContactView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
