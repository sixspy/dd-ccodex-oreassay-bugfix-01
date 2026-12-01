window.OADashboard = {
  props: ["refreshKey"],
  data() { return { d: null, err: "" }; },
  watch: { refreshKey() { this.load(); } },
  async mounted() { await this.load(); },
  methods: {
    async load() {
      try { this.d = await OAApi.dashboard(); this.err = ""; }
      catch (e) { this.err = e.message; }
    }
  },
  template: `
  <div class="view-dashboard">
    <h2 class="section-title">化验交割总览</h2>
    <div class="msg err" v-if="err">{{ err }}</div>
    <div class="anomaly-banner" v-if="d && d.sealed_drift > 0">
      <span class="badge anomaly">封样封条漏时刻埋雷</span>
      {{ d.sealed_drift }} 笔无戳封样已剔出「已封样」并独立挂账，见下方封条时刻漂移段。
    </div>
    <div class="grid-cards" v-if="d">
      <div class="stat" v-for="(v,k) in statMap" :key="k" :class="{'stat-alert': k==='封条漂移' && v>0}"><div class="k">{{ k }}</div><div class="v">{{ v }}</div></div>
    </div>
    <div class="panel" v-if="d && d.seal_drift_rows && d.seal_drift_rows.length">
      <h3>封条时刻漂移挂账（独立异常服务）</h3>
      <table class="data-table">
        <thead><tr><th>sample_code</th><th>lot_code</th><th>status</th><th>sealed_at</th><th>缺陷</th></tr></thead>
        <tbody>
          <tr v-for="r in d.seal_drift_rows" :key="r.sample_id" class="row-bad">
            <td>{{ r.sample_code }}</td><td>{{ r.lot_code }}</td><td>{{ r.status }}</td>
            <td>—</td><td><span class="badge anomaly">封样封条漏时刻埋雷</span></td>
          </tr>
        </tbody>
      </table>
    </div>
    <div class="panel" v-if="d">
      <h3>业务骨架</h3>
      <p>{{ d.skeleton }}</p>
      <h3>H3 备择写路径</h3>
      <ul><li v-for="(h,i) in d.h3_candidates" :key="i">{{ h }}</li></ul>
      <h3>矿批状态分布</h3>
      <div class="grid-cards">
        <div class="stat" v-for="(v,k) in d.lots_by_status" :key="k">
          <div class="k">{{ k }}</div><div class="v">{{ v }}</div>
        </div>
      </div>
    </div>
  </div>`,
  computed: {
    statMap() {
      if (!this.d) return {};
      const d = this.d;
      return {
        "矿山": d.mines,
        "矿批": d.ore_lots,
        "已封样": d.samples_sealed,
        "待封样": d.samples_draft,
        "封条漂移": d.sealed_drift || 0,
        "正式证": d.official_grade_certs,
        "扣湿锁定": d.moisture_locked,
        "交割回写": d.settle_posted,
        "发运放行": d.ship_released,
        "在检批次": d.assay_running,
        "开放退样": d.open_rejects,
        "化验台": d.lab_benches,
      };
    },
  },
};
