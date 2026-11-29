<template>
  <div class="app-shell">
    <aside class="app-side">
      <h1 class="app-title">水域生态治理调度平台</h1>
      <nav class="nav-list">
        <RouterLink v-for="item in navItems" :key="item.path" :to="item.path" class="nav-item">
          {{ item.label }}
        </RouterLink>
      </nav>
    </aside>
    <main class="app-main">
      <header class="app-head">
        <span class="head-desc">环保专员、检测员和治理队长共同管理水体监测、排污溯源与生态修复，确保每一段水域从监测预警到治理验收全程闭环。</span>
        <span class="head-user">当前值班：应用开发组</span>
      </header>
      <RouterView />
    </main>
  </div>
</template>

<script setup lang="ts">
const navItems = [{ label: "运营概览", path: "/" }, { label: "回访授权台", path: "/contact-console" }, { label: "督办详情·回访", path: "/rectify-contact" }, { label: "水体登记", path: "/water_body" }, { label: "采样布点", path: "/sample_point" }, { label: "水质检测", path: "/water_quality" }, { label: "预警规则", path: "/alert_rule" }, { label: "预警事件", path: "/alert_event" }, { label: "排污溯源", path: "/pollution_src" }, { label: "排放记录", path: "/discharge_rec" }, { label: "督办整改", path: "/rectify_order" }, { label: "整改进展", path: "/rectify_prog" }, { label: "生态修复", path: "/eco_restore" }, { label: "修复验收", path: "/restore_check" }, { label: "巡河记录", path: "/river_patrol" }, { label: "监测站点", path: "/monitor_stn" }, { label: "藻华防控", path: "/algae_ctrl" }, { label: "底泥治理", path: "/sediment" }, { label: "湿地保护", path: "/wetland" }, { label: "执法案件", path: "/justice_case" }, { label: "公众举报", path: "/public_report" }]
</script>
