/* RC桁橋 汎用設計計算スタジオ フロントエンド */
(() => {
  const REBAR_SPEC = {
    D6:  { dia: 6.35,  area: 31.67 },
    D10: { dia: 9.53,  area: 71.33 },
    D13: { dia: 12.70, area: 126.70 },
    D16: { dia: 15.90, area: 198.60 },
    D19: { dia: 19.10, area: 286.50 },
    D22: { dia: 22.20, area: 387.10 },
    D25: { dia: 25.40, area: 506.70 },
    D29: { dia: 28.60, area: 642.40 },
    D32: { dia: 31.80, area: 794.20 },
    D35: { dia: 34.90, area: 956.60 },
    D38: { dia: 38.10, area: 1140.00 },
    D41: { dia: 41.30, area: 1340.00 },
    D51: { dia: 50.80, area: 2027.00 },
  };
  const REBARS = Object.keys(REBAR_SPEC);
  const COMPARE_COLORS = ["#1d5fd1", "#d62728", "#137f4b", "#d97706", "#7c3aed", "#0891b2", "#be185d"];

  let projects = [];          // 登録済みプロジェクト一覧 (初期状態は空)
  let activeProjectId = null; // 現在編集中のプロジェクトID
  let isDirty = false;        // 未保存の変更があるか
  let presetTemplates = [];   // 「プリセットから新規作成」用テンプレート
  let factorPresets = {};
  let currentResult = null;
  let compareExtras = [];     // ヘッダー「比較に追加」やファイル一括追加で増えた独立比較項目 { id, name, result, checked }
  let pendingAction = null;   // 未保存モーダルで保留中のアクション
  let pendingCancel = null;   // 未保存モーダルでキャンセル時のロールバック

  const $ = (id) => document.getElementById(id);

  function fillRebarSelect(id, defVal) {
    const sel = $(id);
    sel.innerHTML = REBARS.map((r) => `<option value="${r}" ${r === defVal ? "selected" : ""}>${r}</option>`).join("");
  }

  function parseLayers(str) {
    if (Array.isArray(str)) return str.map((v) => parseInt(v, 10)).filter((v) => v > 0);
    return String(str || "")
      .replace(/、/g, ",")
      .split(",")
      .map((s) => parseInt(s.trim(), 10))
      .filter((v) => Number.isFinite(v) && v > 0);
  }

  function parseSpans(str) {
    if (Array.isArray(str)) return str.map((v) => parseFloat(v)).filter((v) => v > 0);
    const arr = String(str || "")
      .replace(/、/g, ",")
      .split(",")
      .map((s) => parseFloat(s.trim()))
      .filter((v) => Number.isFinite(v) && v > 0);
    return arr.length ? arr : [30];
  }

  function parseHinges(str) {
    if (Array.isArray(str)) return str;
    const out = [];
    String(str || "")
      .split(",")
      .forEach((tok) => {
        const t = tok.trim();
        if (t.includes(":")) {
          const [a, b] = t.split(":");
          const si = parseInt(a.trim(), 10);
          const pos = parseFloat(b.trim());
          if (Number.isFinite(si) && Number.isFinite(pos)) out.push([si, pos]);
        }
      });
    return out;
  }

  function updateConditionalFields() {
    const st = $("section_type").value;
    $("secFlangeTopRow").classList.toggle("hidden", st === "RECT");
    $("secBwWrap").classList.toggle("hidden", st === "BOX");
    $("secBotRow").classList.toggle("hidden", st === "RECT" || st === "T");
    $("secBoxRow").classList.toggle("hidden", st !== "BOX");

    const bt = $("bridge_type").value;
    $("gerberFields").classList.toggle("hidden", bt !== "GERBER");
    $("rahmenFields").classList.toggle("hidden", bt !== "RAHMEN");

    $("haunchFields").classList.toggle("hidden", !$("variable_depth").checked);
    $("movingLoadFields").classList.toggle("hidden", !$("use_moving_live_load").checked);
  }

  function readFormConfig() {
    const num = (id, fallback = 0) => {
      const v = parseFloat($(id).value);
      return Number.isFinite(v) ? v : fallback;
    };
    const optNum = (id) => {
      const s = $(id).value.trim();
      if (!s) return null;
      const v = parseFloat(s);
      return Number.isFinite(v) ? v : null;
    };

    return {
      project_name: $("project_name").value.trim() || "RC桁橋 設計計算",
      code: $("code").value,
      environment: $("environment").value,
      check_scope: $("check_scope").value || "ALL",
      material: {
        fck: num("fck", 30),
        steel_grade: $("steel_grade").value,
        stirrup_grade: $("steel_grade").value,
        gamma_rc: num("gamma_rc", 24.5),
        g_max: num("g_max", 20),
        modular_ratio_n: optNum("modular_ratio_n"),
      },
      factors: {
        gamma_c: num("gamma_c", 1.0),
        gamma_s: num("gamma_s", 1.0),
        gamma_b_bending: num("gamma_b_bending", 1.0),
        gamma_b_shear: num("gamma_b_shear", 1.0),
        phi_b: num("phi_b", 0.9),
        phi_s: num("phi_s", 0.85),
        gamma_fd1: num("gamma_fd1", 1.1),
        gamma_fd2: num("gamma_fd1", 1.1),
        gamma_fl: num("gamma_fl", 1.3),
        gamma_fl_sls: num("gamma_fl_sls", 1.0),
        gamma_a: num("gamma_a", 1.0),
        gamma_i: num("gamma_i", 1.0),
      },
      section: {
        section_type: $("section_type").value,
        h: num("sec_h", 2200),
        b_top: num("sec_b_top", 1000),
        t_top: num("sec_t_top", 250),
        b_w: num("sec_b_w", 450),
        b_bot: num("sec_b_bot", 1000),
        t_bot: num("sec_t_bot", 250),
        n_webs: parseInt($("sec_n_webs").value, 10) || 2,
        t_web: num("sec_t_web", 200),
        bottom_rebar: {
          bar_name: $("bot_bar").value,
          layers: $("bot_layers").value,
          cover: num("bot_cover", 40),
          vertical_clear_spacing: $("bot_layers").dataset.vclear ? parseFloat($("bot_layers").dataset.vclear) : null,
        },
        top_rebar: {
          bar_name: $("top_bar").value,
          layers: $("top_layers").value,
          cover: num("top_cover", 40),
          vertical_clear_spacing: $("top_layers").dataset.vclear ? parseFloat($("top_layers").dataset.vclear) : null,
        },
        stirrup_bar: $("stirrup_bar").value,
        stirrup_legs: parseInt($("stirrup_legs").value, 10) || 2,
        stirrup_spacing: num("stirrup_spacing", 150),
      },
      loads: {
        include_self_weight: $("include_self_weight").checked,
        w_dead_extra: num("w_dead_extra", 0),
        w_live_uniform: num("w_live_uniform", 52),
        use_moving_live_load: $("use_moving_live_load").checked,
        p1_load: num("p1_load", 0),
        p1_length: num("p1_length", 10),
        impact_factor: num("impact_factor", 0),
      },
      bridge: {
        bridge_type: $("bridge_type").value,
        spans: $("spans").value,
        gerber_hinges: $("gerber_hinges").value,
        pier_height: num("pier_height", 10),
        pier_width: num("pier_width", 1000),
        pier_depth: num("pier_depth", 1400),
        pier_base_fixed: $("pier_base_fixed").checked,
        variable_depth: $("variable_depth").checked,
        h_support: optNum("h_support"),
        haunch_ratio: num("haunch_ratio", 0.25),
        deflection_limit_ratio: num("deflection_limit_ratio", 600),
      },
    };
  }

  function applyConfigToForm(cfg) {
    $("project_name").value = cfg.project_name || "";
    $("code").value = cfg.code || "JRA";
    $("environment").value = cfg.environment || "NORMAL";
    $("check_scope").value = cfg.check_scope || "ALL";

    const m = cfg.material || {};
    $("fck").value = m.fck ?? 30;
    $("steel_grade").value = m.steel_grade || "SD345";
    $("gamma_rc").value = m.gamma_rc ?? 24.5;
    $("g_max").value = m.g_max ?? 20;
    $("modular_ratio_n").value = m.modular_ratio_n ?? "";

    applyFactorsToForm(cfg.factors || factorPresets[cfg.code] || {});

    const s = cfg.section || {};
    $("section_type").value = s.section_type || "BOX";
    $("sec_h").value = s.h ?? 2200;
    $("sec_b_top").value = s.b_top ?? 1000;
    $("sec_t_top").value = s.t_top ?? 250;
    $("sec_b_w").value = s.b_w ?? 450;
    $("sec_b_bot").value = s.b_bot ?? 1000;
    $("sec_t_bot").value = s.t_bot ?? 250;
    $("sec_n_webs").value = s.n_webs ?? 2;
    $("sec_t_web").value = s.t_web ?? 200;

    const br = s.bottom_rebar || {};
    $("bot_bar").value = br.bar_name || "D35";
    $("bot_layers").value = Array.isArray(br.layers) ? br.layers.join(", ") : (br.layers || "");
    $("bot_cover").value = br.cover ?? 40;
    $("bot_layers").dataset.vclear = br.vertical_clear_spacing != null ? String(br.vertical_clear_spacing) : "";

    const tr = s.top_rebar || {};
    $("top_bar").value = tr.bar_name || "D35";
    $("top_layers").value = Array.isArray(tr.layers) ? tr.layers.join(", ") : (tr.layers || "");
    $("top_cover").value = tr.cover ?? 40;
    $("top_layers").dataset.vclear = tr.vertical_clear_spacing != null ? String(tr.vertical_clear_spacing) : "";

    $("stirrup_bar").value = s.stirrup_bar || "D16";
    $("stirrup_legs").value = s.stirrup_legs ?? 4;
    $("stirrup_spacing").value = s.stirrup_spacing ?? 150;

    const l = cfg.loads || {};
    $("include_self_weight").checked = l.include_self_weight !== false;
    $("w_dead_extra").value = l.w_dead_extra ?? 0;
    $("w_live_uniform").value = l.w_live_uniform ?? 52;
    $("use_moving_live_load").checked = !!l.use_moving_live_load;
    $("p1_load").value = l.p1_load ?? 0;
    $("p1_length").value = l.p1_length ?? 10;
    $("impact_factor").value = l.impact_factor ?? 0;

    const b = cfg.bridge || {};
    $("bridge_type").value = b.bridge_type || "CONTINUOUS";
    $("spans").value = Array.isArray(b.spans) ? b.spans.join(", ") : (b.spans || "30, 40, 30");
    $("gerber_hinges").value = Array.isArray(b.gerber_hinges)
      ? b.gerber_hinges.map((h) => `${h[0]}:${h[1]}`).join(", ")
      : (b.gerber_hinges || "");
    $("pier_height").value = b.pier_height ?? 10;
    $("pier_width").value = b.pier_width ?? 1000;
    $("pier_depth").value = b.pier_depth ?? 1400;
    $("pier_base_fixed").checked = b.pier_base_fixed !== false;
    $("variable_depth").checked = !!b.variable_depth;
    $("h_support").value = b.h_support ?? 3000;
    $("haunch_ratio").value = b.haunch_ratio ?? 0.25;
    $("deflection_limit_ratio").value = b.deflection_limit_ratio ?? 600;

    updateConditionalFields();
  }

  function applyFactorsToForm(f) {
    if (!f) return;
    $("gamma_c").value = f.gamma_c ?? 1.0;
    $("gamma_s").value = f.gamma_s ?? 1.0;
    $("gamma_b_bending").value = f.gamma_b_bending ?? 1.0;
    $("gamma_b_shear").value = f.gamma_b_shear ?? 1.0;
    $("phi_b").value = f.phi_b ?? 0.9;
    $("phi_s").value = f.phi_s ?? 0.85;
    $("gamma_fd1").value = f.gamma_fd1 ?? 1.1;
    $("gamma_fl").value = f.gamma_fl ?? 1.3;
    $("gamma_fl_sls").value = f.gamma_fl_sls ?? 1.0;
    $("gamma_a").value = f.gamma_a ?? 1.0;
    $("gamma_i").value = f.gamma_i ?? 1.0;
  }

  function showError(msg) {
    const el = $("errorBanner");
    if (!msg) {
      el.classList.add("hidden");
      el.textContent = "";
    } else {
      el.classList.remove("hidden");
      el.textContent = `エラー: ${msg}`;
    }
  }

  /* 照査結果スロットの表示・非表示切替 (欄は残したまま中身だけ非表示) */
  function setResultsVisible(visible) {
    document.querySelectorAll(".result-slot").forEach((el) => {
      el.classList.toggle("result-hidden", !visible);
    });
    if (!visible) {
      currentResult = null;
      document.querySelectorAll(".kpi-card").forEach((card) => {
        card.classList.remove("ok", "ng");
      });
    }
  }

  /* フォーム入力からクライアント側で断面形状・配筋・橋梁側面を即時計算して描画 (照査は実行しない) */
  function computeClientSectionGeom(cfg) {
    const s = cfg.section;
    const h = Math.max(50, s.h || 100);
    const b_top = Math.max(50, s.b_top || 100);
    const t_top = Math.max(10, Math.min(h - 10, s.t_top || 100));
    const t_bot = Math.max(10, Math.min(h - t_top - 10, s.t_bot || 100));
    const b_w = Math.max(20, s.b_w || 200);
    const b_bot = Math.max(50, s.b_bot || b_top);
    const n_webs = Math.max(1, s.n_webs || 2);
    const t_web = Math.max(20, s.t_web || 150);

    let strips = [];
    if (s.section_type === "RECT") {
      strips = [[0, h, b_top]];
    } else if (s.section_type === "T") {
      strips = [[0, t_top, b_top], [t_top, h, b_w]];
    } else if (s.section_type === "I") {
      strips = [[0, t_top, b_top], [t_top, h - t_bot, b_w], [h - t_bot, h, b_bot]];
    } else {
      strips = [[0, t_top, b_top], [t_top, h - t_bot, n_webs * t_web], [h - t_bot, h, b_bot]];
    }

    const area_mm2 = strips.reduce((acc, [y0, y1, w]) => acc + (y1 - y0) * w, 0);
    const yg = strips.reduce((acc, [y0, y1, w]) => acc + (y1 - y0) * w * 0.5 * (y0 + y1), 0) / Math.max(area_mm2, 1);
    const ig_mm4 = strips.reduce((acc, [y0, y1, w]) => {
      const dh = y1 - y0;
      const ym = 0.5 * (y0 + y1);
      return acc + (w * dh ** 3) / 12 + w * dh * (ym - yg) ** 2;
    }, 0);

    const d_st = (REBAR_SPEC[s.stirrup_bar] || REBAR_SPEC.D13).dia;
    const buildLayers = (arr, side) => {
      const counts = parseLayers(arr.layers);
      if (!counts.length) return [];
      const spec = REBAR_SPEC[arr.bar_name] || REBAR_SPEC.D32;
      const d_bar = spec.dia;
      const cover = Math.max(0, arr.cover || 0);
      const v_clear = arr.vertical_clear_spacing != null ? arr.vertical_clear_spacing : Math.max(20, d_bar);

      return counts.map((cnt, idx) => {
        const dist = cover + d_st + 0.5 * d_bar + idx * (d_bar + v_clear);
        const y_from_top = side === "top" ? dist : h - dist;
        const y_upper = y_from_top - 0.5 * d_bar;
        const y_lower = y_from_top + 0.5 * d_bar;

        let zone = "flange";
        let avail_w = b_top;
        if (s.section_type === "RECT") {
          zone = "flange";
          avail_w = b_top;
        } else if (s.section_type === "T") {
          if (side === "bottom") {
            zone = "web";
            avail_w = b_w;
          } else if (y_lower <= t_top + 1e-9) {
            zone = "flange";
            avail_w = b_top;
          } else {
            zone = "web";
            avail_w = b_w;
          }
        } else if (s.section_type === "I") {
          if (side === "top") {
            zone = y_lower <= t_top + 1e-9 ? "flange" : "web";
            avail_w = zone === "flange" ? b_top : b_w;
          } else {
            zone = y_upper >= h - t_bot - 1e-9 ? "flange" : "web";
            avail_w = zone === "flange" ? b_bot : b_w;
          }
        } else {
          // BOX
          if (side === "top") {
            zone = y_lower <= t_top + 1e-9 ? "flange" : "web";
            avail_w = zone === "flange" ? b_top : t_web;
          } else {
            zone = y_upper >= h - t_bot - 1e-9 ? "flange" : "web";
            avail_w = zone === "flange" ? b_bot : t_web;
          }
        }

        let clear_h = 0;
        let center_h = 0;
        let x_positions = [];

        if (s.section_type === "BOX" && zone === "web") {
          const web_centers = n_webs === 1
            ? [0.0]
            : Array.from({ length: n_webs }, (_, k) => {
                const lc = -0.5 * b_bot + 0.5 * t_web;
                const rc = 0.5 * b_bot - 0.5 * t_web;
                return lc + (k * (rc - lc)) / (n_webs - 1);
              });
          const base = Math.floor(cnt / n_webs);
          const rem = cnt % n_webs;
          const n_max = Math.ceil(cnt / n_webs);
          const inner_w = t_web - 2 * (cover + d_st);
          if (n_max > 1) {
            clear_h = (inner_w - n_max * d_bar) / (n_max - 1);
            center_h = clear_h + d_bar;
          } else {
            clear_h = inner_w - d_bar;
            center_h = inner_w;
          }
          web_centers.forEach((wc, k) => {
            const nk = base + (k < rem ? 1 : 0);
            if (nk <= 0) return;
            if (nk === 1) {
              x_positions.push(wc);
            } else {
              const ch_k = (inner_w - nk * d_bar) / (nk - 1) + d_bar;
              const span_k = (nk - 1) * ch_k;
              for (let i = 0; i < nk; i++) {
                x_positions.push(wc - 0.5 * span_k + i * ch_k);
              }
            }
          });
        } else {
          const inner_w = avail_w - 2 * (cover + d_st);
          if (cnt > 1) {
            clear_h = (inner_w - cnt * d_bar) / (cnt - 1);
            center_h = clear_h + d_bar;
            const span_w = (cnt - 1) * center_h;
            for (let i = 0; i < cnt; i++) {
              x_positions.push(-0.5 * span_w + i * center_h);
            }
          } else {
            clear_h = inner_w - d_bar;
            center_h = inner_w;
            x_positions = [0.0];
          }
        }

        return {
          side,
          layer_index: idx,
          bar_name: arr.bar_name,
          bar_dia: d_bar,
          count: cnt,
          area: cnt * spec.area,
          y_from_top,
          center_h_spacing: Math.max(d_bar, center_h),
          zone,
          x_positions,
        };
      });
    };

    const botLayers = buildLayers(s.bottom_rebar, "bottom");
    const topLayers = buildLayers(s.top_rebar, "top");
    const as_bot = botLayers.reduce((a, l) => a + l.area, 0);
    const as_top = topLayers.reduce((a, l) => a + l.area, 0);
    const d_pos = as_bot > 0 ? botLayers.reduce((a, l) => a + l.area * l.y_from_top, 0) / as_bot : h - 60;
    const d_neg = as_top > 0 ? h - topLayers.reduce((a, l) => a + l.area * l.y_from_top, 0) / as_top : h - 60;

    return {
      section_type: s.section_type,
      h,
      b_top,
      t_top,
      b_w: s.section_type === "BOX" ? n_webs * t_web : (s.section_type === "RECT" ? b_top : b_w),
      b_bot,
      t_bot,
      n_webs,
      t_web,
      area_m2: area_mm2 * 1e-6,
      inertia_gross_m4: ig_mm4 * 1e-12,
      as_bot,
      as_top,
      d_pos,
      d_neg,
      strips,
      rebar_layers: [...topLayers, ...botLayers],
    };
  }

  function renderSectionSvgFromGeom(g, neutralAxisX = null) {
    const W = 340, H = 310, pad = 36;
    const maxDimW = Math.max(g.b_top, g.b_bot || 0, g.b_w || 0, 1);
    const scale = Math.min((W - 2 * pad) / maxDimW, (H - 2 * pad) / Math.max(g.h, 1));
    const cx = W / 2;
    const topY = (H - g.h * scale) / 2;

    let shapes = "";
    if (g.section_type === "BOX") {
      const bt = g.b_top * scale, bb = g.b_bot * scale;
      const tt = g.t_top * scale, tb = g.t_bot * scale;
      const hh = g.h * scale;
      const pts = [
        [cx - bt / 2, topY], [cx + bt / 2, topY],
        [cx + bt / 2, topY + tt], [cx + bb / 2, topY + tt],
        [cx + bb / 2, topY + hh], [cx - bb / 2, topY + hh],
        [cx - bb / 2, topY + tt], [cx - bt / 2, topY + tt],
      ].map((p) => p.join(",")).join(" ");
      shapes += `<polygon points="${pts}" fill="#dbe4ee" stroke="#334155" stroke-width="1.5"/>`;
      const voidW = Math.max(0, (g.b_bot - g.n_webs * g.t_web) * scale);
      const voidH = Math.max(0, hh - tt - tb);
      if (voidW > 0 && voidH > 0) {
        shapes += `<rect x="${cx - voidW / 2}" y="${topY + tt}" width="${voidW}" height="${voidH}" fill="#ffffff" stroke="#334155" stroke-width="1.2"/>`;
      }
    } else {
      for (const [y0, y1, w] of g.strips) {
        const rw = w * scale;
        const rh = Math.max(0, (y1 - y0) * scale);
        shapes += `<rect x="${cx - rw / 2}" y="${topY + y0 * scale}" width="${rw}" height="${rh}" fill="#dbe4ee" stroke="#334155" stroke-width="1.3"/>`;
      }
    }

    // 照査済みの場合のみ中立軸ラインを表示
    if (neutralAxisX !== null && Number.isFinite(neutralAxisX)) {
      const naY = topY + neutralAxisX * scale;
      shapes += `<line x1="${pad - 12}" y1="${naY}" x2="${W - pad + 12}" y2="${naY}" stroke="#0ea5e9" stroke-width="1.4" stroke-dasharray="5,3"/>`;
      shapes += `<text x="${W - pad + 14}" y="${naY + 4}" font-size="10" fill="#0369a1" font-weight="700">x=${neutralAxisX.toFixed(1)}mm</text>`;
    }

    // 鉄筋描画 (x_positions を使用)
    for (const l of g.rebar_layers) {
      const ry = topY + l.y_from_top * scale;
      const r = Math.max(2.3, (l.bar_dia * scale) / 2);
      const color = l.side === "bottom" ? "#dc2626" : "#2563eb";
      const xs = (l.x_positions && l.x_positions.length)
        ? l.x_positions
        : (l.count === 1
            ? [0]
            : Array.from({ length: l.count }, (_, i) => {
                const spanW = (l.count - 1) * l.center_h_spacing;
                return -spanW / 2 + (spanW * i) / (l.count - 1);
              }));
      for (const xMm of xs) {
        const rx = cx + xMm * scale;
        shapes += `<circle cx="${rx}" cy="${ry}" r="${r}" fill="${color}" stroke="#0f172a" stroke-width="0.6"/>`;
      }
    }

    shapes += `<text x="${cx}" y="${topY - 8}" text-anchor="middle" font-size="10.5" fill="#334155">b_top = ${g.b_top} mm</text>`;
    shapes += `<text x="12" y="${topY + (g.h * scale) / 2}" text-anchor="middle" font-size="10.5" fill="#334155" transform="rotate(-90 12 ${topY + (g.h * scale) / 2})">h = ${g.h} mm</text>`;

    $("sectionSvgWrap").innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">${shapes}</svg>`;
    $("sectionMeta").innerHTML = `
      <div class="meta-item span-2"><span>断面形状 / 主要寸法</span><strong>${g.section_type} / h=${g.h}mm / b=${g.b_top}mm</strong></div>
      <div class="meta-item"><span>断面積 A</span><strong>${g.area_m2.toFixed(4)} m²</strong></div>
      <div class="meta-item"><span>全断面二次モーメント Ig</span><strong>${g.inertia_gross_m4.toFixed(5)} m⁴</strong></div>
      <div class="meta-item"><span>下側鉄筋 As / 有効高 d</span><strong>${g.as_bot.toFixed(0)} mm² / ${g.d_pos.toFixed(1)} mm</strong></div>
      <div class="meta-item"><span>上側鉄筋 As' / 有効高 d'</span><strong>${g.as_top.toFixed(0)} mm² / ${g.d_neg.toFixed(1)} mm</strong></div>
    `;
  }

  function renderBridgeSvgFromConfig(cfg) {
    const b = cfg.bridge;
    const spans = parseSpans(b.spans);
    const totalL = spans.reduce((a, c) => a + c, 0);
    const baseH = Math.max(50, cfg.section.h || 100);
    const hSup = b.variable_depth && b.h_support ? Math.max(baseH, b.h_support) : baseH;
    const hr = Math.max(0, Math.min(0.5, b.haunch_ratio ?? 0.25));

    $("bridgeBadge").textContent = `${b.bridge_type} / 総橋長 ${totalL.toFixed(1)} m`;

    const W = 640, H = 145, padX = 36, deckY = 36;
    const sx = (x) => padX + (x / totalL) * (W - 2 * padX);
    const hScale = 34 / Math.max(baseH, hSup);

    // 橋軸方向サンプル点と桁高プロファイル
    const ptsX = [];
    const ptsH = [];
    let cum = 0;
    const supports = [0];
    spans.forEach((L, spIdx) => {
      const hasL = spans.length === 1 ? true : spIdx > 0;
      const hasR = spans.length === 1 ? true : spIdx < spans.length - 1;
      const hLen = hr * L;
      const nSeg = 20;
      for (let k = 0; k <= nSeg; k++) {
        const xl = (L * k) / nSeg;
        let hl = baseH;
        if (b.variable_depth && b.h_support && hLen > 0) {
          if (hasL && xl < hLen) hl = hSup + (baseH - hSup) * (xl / hLen);
          else if (hasR && L - xl < hLen) hl = hSup + (baseH - hSup) * ((L - xl) / hLen);
        }
        ptsX.push(cum + xl);
        ptsH.push(hl);
      }
      cum += L;
      supports.push(cum);
    });

    const topPts = `${sx(0)},${deckY} ${sx(totalL)},${deckY}`;
    const botPts = [];
    for (let i = ptsX.length - 1; i >= 0; i--) {
      botPts.push(`${sx(ptsX[i]).toFixed(1)},${(deckY + ptsH[i] * hScale).toFixed(1)}`);
    }
    let svg = `<polygon points="${topPts} ${botPts.join(" ")}" fill="#cbd5e1" stroke="#1e293b" stroke-width="1.4"/>`;

    supports.forEach((spX, idx) => {
      const px = sx(spX);
      const isEnd = idx === 0 || idx === supports.length - 1;
      const localH = (b.variable_depth && (!isEnd || spans.length === 1) && b.h_support ? hSup : baseH) * hScale;
      const sy = deckY + localH;

      if (b.bridge_type === "RAHMEN" && !isEnd) {
        svg += `<rect x="${px - 7}" y="${sy - 2}" width="14" height="52" fill="#94a3b8" stroke="#1e293b" stroke-width="1.2"/>`;
        svg += `<line x1="${px - 15}" y1="${sy + 50}" x2="${px + 15}" y2="${sy + 50}" stroke="#1e293b" stroke-width="2"/>`;
      } else {
        svg += `<polygon points="${px},${sy} ${px - 8},${sy + 14} ${px + 8},${sy + 14}" fill="#475569"/>`;
        if (idx > 0 && b.bridge_type !== "SIMPLE") {
          svg += `<line x1="${px - 10}" y1="${sy + 17}" x2="${px + 10}" y2="${sy + 17}" stroke="#475569" stroke-width="1.5"/>`;
        }
      }
      svg += `<text x="${px}" y="${H - 6}" text-anchor="middle" font-size="10" fill="#475569">${spX.toFixed(1)}m</text>`;
    });

    if (b.bridge_type === "GERBER") {
      const parsedH = parseHinges(b.gerber_hinges);
      const hinges = parsedH.length
        ? parsedH
        : (spans.length >= 3 ? [[1, 0.2 * spans[1]], [1, 0.8 * spans[1]]] : []);
      let acc = 0;
      const spanStarts = spans.map((sp) => { const s = acc; acc += sp; return s; });
      hinges.forEach(([si, loc]) => {
        if (si >= 0 && si < spanStarts.length) {
          const hx = sx(spanStarts[si] + loc);
          svg += `<circle cx="${hx}" cy="${deckY + 12}" r="4.5" fill="#fff" stroke="#dc2626" stroke-width="2"/>`;
          svg += `<text x="${hx}" y="${deckY - 6}" text-anchor="middle" font-size="9.5" fill="#dc2626" font-weight="700">H</text>`;
        }
      });
    }

    let cxAcc = 0;
    spans.forEach((sp) => {
      const mid = sx(cxAcc + sp / 2);
      svg += `<text x="${mid}" y="18" text-anchor="middle" font-size="10.5" fill="#1d5fd1" font-weight="700">L=${sp}m</text>`;
      cxAcc += sp;
    });

    $("bridgeSvgWrap").innerHTML = `<svg width="100%" viewBox="0 0 ${W} ${H}">${svg}</svg>`;
  }

  function setDirty(flag) {
    isDirty = !!flag;
    $("dirtyDot").classList.toggle("hidden", !isDirty);
  }

  /* フォーム変更時: 断面・橋梁の可視化のみ即時更新し、照査結果欄は残したまま非表示にする */
  function onFormChanged(markDirty = true) {
    updateConditionalFields();
    const cfg = readFormConfig();
    const geom = computeClientSectionGeom(cfg);
    renderSectionSvgFromGeom(geom, null);
    renderBridgeSvgFromConfig(cfg);
    setResultsVisible(false);
    if (markDirty) {
      setDirty(true);
    }
  }

  function sortByName(list) {
    return [...list].sort((a, b) => String(a.name || "").localeCompare(String(b.name || ""), "ja"));
  }

  function truncateLabel(str, maxLen = 18) {
    const s = String(str || "");
    return s.length > maxLen ? `${s.slice(0, maxLen - 1)}…` : s;
  }

  let backendMode = null;     // "server" | "pyodide"
  let pyodideReadyPromise = null;
  let pyodideInstance = null;

  const PY_FILES = [
    "__init__.py",
    "config.py",
    "materials.py",
    "section.py",
    "structural_analysis.py",
    "bending.py",
    "shear.py",
    "serviceability.py",
    "anchorage.py",
    "runner.py",
    "report.py",
    "web_api.py",
  ];

  async function detectBackendMode() {
    if (backendMode) return backendMode;
    try {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), 1200);
      const resp = await fetch("/api/health", { signal: ctrl.signal });
      clearTimeout(timer);
      const ct = resp.headers.get("Content-Type") || "";
      if (resp.ok && ct.includes("application/json")) {
        const j = await resp.json();
        if (j && j.status === "ok") {
          backendMode = "server";
          return backendMode;
        }
      }
    } catch {
      // ローカルサーバーなし -> Pyodide (GitHub Pages / 静的ホスティング) モード
    }
    backendMode = "pyodide";
    return backendMode;
  }

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      if (document.querySelector(`script[src="${src}"]`)) {
        resolve();
        return;
      }
      const s = document.createElement("script");
      s.src = src;
      s.onload = resolve;
      s.onerror = () => reject(new Error(`スクリプトの読み込みに失敗しました: ${src}`));
      document.head.appendChild(s);
    });
  }

  async function ensurePyodideReady() {
    if (pyodideReadyPromise) return pyodideReadyPromise;
    pyodideReadyPromise = (async () => {
      const calcBtn = $("btnCalculate");
      const prevText = calcBtn ? calcBtn.textContent : "設計計算を実行";
      if (calcBtn && !calcBtn.disabled) calcBtn.textContent = "Python初期化中...";
      try {
        await loadScript("https://cdn.jsdelivr.net/pyodide/v0.27.4/full/pyodide.js");
        const pyodide = await window.loadPyodide();
        await pyodide.loadPackage("numpy");
        pyodide.FS.mkdirTree("/home/pyodide/rc_bridge_design");
        await Promise.all(
          PY_FILES.map(async (fname) => {
            const r = await fetch(`py/rc_bridge_design/${fname}`);
            if (!r.ok) throw new Error(`Pythonモジュールの取得に失敗: ${fname}`);
            const code = await r.text();
            pyodide.FS.writeFile(`/home/pyodide/rc_bridge_design/${fname}`, code, { encoding: "utf8" });
          })
        );
        pyodide.runPython("import sys\nif '/home/pyodide' not in sys.path:\n    sys.path.insert(0, '/home/pyodide')\nfrom rc_bridge_design import web_api");
        pyodideInstance = pyodide;
        return pyodide;
      } finally {
        if (calcBtn && calcBtn.textContent === "Python初期化中...") {
          calcBtn.textContent = prevText;
        }
      }
    })();
    return pyodideReadyPromise;
  }

  async function apiCalculate(cfg) {
    const mode = await detectBackendMode();
    if (mode === "pyodide") {
      const pyodide = await ensurePyodideReady();
      pyodide.globals.set("_req_json", JSON.stringify(cfg));
      const outJson = pyodide.runPython("web_api.calculate_json(_req_json, True)");
      return JSON.parse(outJson);
    }

    const resp = await fetch("/api/calculate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(cfg),
    });
    const text = await resp.text();
    let data;
    try {
      data = JSON.parse(text);
    } catch {
      throw new Error(`サーバーから不正な応答が返りました (HTTP ${resp.status})`);
    }
    if (!resp.ok) {
      throw new Error(data.error || `計算エラー (HTTP ${resp.status})`);
    }
    return data;
  }

  async function apiCompareConfigs(configs) {
    const mode = await detectBackendMode();
    if (mode === "pyodide") {
      const pyodide = await ensurePyodideReady();
      pyodide.globals.set("_req_configs_json", JSON.stringify(configs));
      const outJson = pyodide.runPython("web_api.compare_configs_json(_req_configs_json)");
      return JSON.parse(outJson).results;
    }

    try {
      const resp = await fetch("/api/compare_configs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ configs }),
      });
      const ct = resp.headers.get("Content-Type") || "";
      if (ct.includes("application/json")) {
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.error || "一括比較計算に失敗しました");
        return data.results;
      }
    } catch (e) {
      if (!String(e.message || "").includes("Unexpected token")) {
        // フォールバック
      }
    }
    return Promise.all(configs.map((c) => apiCalculate(c)));
  }

  /* ヘッダーのプロジェクト選択ドロップダウンを再描画 (名前順ソート) */
  function refreshProjectSelect() {
    const sel = $("projectSelect");
    const sorted = sortByName(projects);
    sel.innerHTML = `<option value="">${sorted.length ? `プロジェクト選択 (${sorted.length}件)` : "プロジェクト未登録 (0件)"}</option>`;
    sorted.forEach((p) => {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.name;
      sel.appendChild(opt);
    });
    sel.value = activeProjectId || "";
  }

  function refreshPresetTemplateSelect() {
    const sel = $("presetTemplateSelect");
    sel.innerHTML = `<option value="">プリセットを選択...</option>`;
    presetTemplates.forEach((p) => {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = truncateLabel(p.label, 18);
      opt.title = p.label;
      sel.appendChild(opt);
    });
  }

  async function saveCurrentProject() {
    showError("");
    const cfg = readFormConfig();
    let resultToStore = currentResult ? JSON.parse(JSON.stringify(currentResult)) : null;
    if (!resultToStore) {
      try {
        resultToStore = await apiCalculate(cfg);
      } catch (err) {
        showError(err.message);
      }
    }

    if (activeProjectId) {
      const target = projects.find((p) => p.id === activeProjectId);
      if (target) {
        target.name = cfg.project_name;
        target.config = JSON.parse(JSON.stringify(cfg));
        target.result = resultToStore;
        if (target.checked === undefined) target.checked = true;
      }
    } else {
      const id = `proj_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
      projects.push({
        id,
        name: cfg.project_name,
        config: JSON.parse(JSON.stringify(cfg)),
        result: resultToStore,
        checked: true,
      });
      activeProjectId = id;
    }
    setDirty(false);
    refreshProjectSelect();
    renderCompareTab();
  }

  async function saveAsNewProject(newName) {
    showError("");
    $("project_name").value = newName;
    const cfg = readFormConfig();
    let resultToStore = currentResult ? JSON.parse(JSON.stringify(currentResult)) : null;
    if (!resultToStore) {
      try {
        resultToStore = await apiCalculate(cfg);
      } catch (err) {
        showError(err.message);
      }
    }
    const id = `proj_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
    projects.push({
      id,
      name: cfg.project_name,
      config: JSON.parse(JSON.stringify(cfg)),
      result: resultToStore,
      checked: true,
    });
    activeProjectId = id;
    setDirty(false);
    refreshProjectSelect();
    renderCompareTab();
  }

  /* 未保存変更がある場合に警告モーダルを表示してガード */
  function guardUnsaved(actionFn, onCancelFn = null) {
    if (!isDirty) {
      actionFn();
      return;
    }
    pendingAction = actionFn;
    pendingCancel = onCancelFn;
    $("unsavedModal").classList.remove("hidden");
  }

  function loadProjectIntoEditor(proj) {
    activeProjectId = proj.id;
    applyConfigToForm(proj.config);
    onFormChanged(false);
    setDirty(false);
    if (proj.result) {
      currentResult = JSON.parse(JSON.stringify(proj.result));
      renderAll(currentResult);
      setResultsVisible(true);
    }
    refreshProjectSelect();
  }

  async function runCalculation() {
    showError("");
    const btn = $("btnCalculate");
    btn.disabled = true;
    btn.textContent = "計算中...";
    try {
      const payload = readFormConfig();
      const data = await apiCalculate(payload);
      currentResult = data;
      renderAll(data);
      setResultsVisible(true);
    } catch (err) {
      showError(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "設計計算を実行";
    }
  }

  function badgeHtml(ok) {
    return ok ? `<span class="badge-ok">OK</span>` : `<span class="badge-ng">NG</span>`;
  }

  function setKpi(id, val, state) {
    const card = $(id);
    card.classList.remove("ok", "ng");
    if (state === true) card.classList.add("ok");
    if (state === false) card.classList.add("ng");
    card.querySelector(".kpi-value").textContent = val;
  }

  function renderAll(data) {
    const sum = data.summary;
    const bp = data.bending.pos_fiber;
    const bn = data.bending.neg_fiber;
    const sh = data.shear;
    const slsP = data.serviceability.pos;
    const slsN = data.serviceability.neg;
    const df = data.serviceability.deflection;

    const isBendOnly = (sum.check_scope || data.config.check_scope) === "BENDING_ONLY";
    setKpi("kpiOverall", sum.ok_all ? "OK" : "NG", sum.ok_all);
    setKpi("kpiPosBend", bp.ratio.toFixed(3), bp.ok && bp.pt_ok);
    if (bn) {
      setKpi("kpiNegBend", bn.ratio.toFixed(3), bn.ok && bn.pt_ok);
    } else {
      setKpi("kpiNegBend", "—", true);
    }
    setKpi("kpiShear", `${sh.shear_ratio.toFixed(3)}${isBendOnly ? " (参考)" : ""}`, isBendOnly ? null : sh.ok);

    const worstSls = slsN && slsN.crack_width_mm > slsP.crack_width_mm ? slsN : slsP;
    setKpi(
      "kpiCrack",
      `${worstSls.crack_width_mm.toFixed(3)} mm${isBendOnly ? " (参考)" : ""}`,
      isBendOnly ? null : (slsP.ok_crack && (!slsN || slsN.ok_crack))
    );
    setKpi("kpiDefl", `${df.delta_live_mm.toFixed(1)} mm${isBendOnly ? " (参考)" : ""}`, isBendOnly ? null : df.ok);
    setKpi("kpiVol", `${sum.total_concrete_volume_m3.toFixed(1)} m³`, null);

    renderSectionSvgFromGeom(data.section_geom, bp.neutral_axis_x_mm);
    renderBridgeSvgFromConfig(data.config);
    renderProgressBars(data);
    renderChecksTables(data);
    renderDiagrams(data);
    renderMphiSvg(data);
    renderTheoryGuide(data);
    $("reportPre").textContent = data.report_md;
  }

  function renderProgressBars(data) {
    const bp = data.bending.pos_fiber;
    const bn = data.bending.neg_fiber;
    const sh = data.shear;
    const slsP = data.serviceability.pos;
    const slsN = data.serviceability.neg;
    const df = data.serviceability.deflection;

    const isBendOnly = (data.summary.check_scope || data.config.check_scope) === "BENDING_ONLY";
    const items = [
      { label: "終局正曲げ (γi·Md+ / Mud+)", ratio: bp.ratio, ok: bp.ok && bp.pt_ok },
      ...(bn ? [{ label: "終局負曲げ (γi·|Md-| / Mud-)", ratio: bn.ratio, ok: bn.ok && bn.pt_ok }] : []),
      { label: `せん断耐力 (γi·|Vd| / Vud)${isBendOnly ? " [参考]" : ""}`, ratio: sh.shear_ratio, ok: sh.ok_strength },
      { label: `斜め圧縮破壊 (γi·|Vd| / Vwcd)${isBendOnly ? " [参考]" : ""}`, ratio: sh.web_crush_ratio, ok: sh.ok_web_crush },
      { label: `正曲げひび割れ幅 (w / wa)${isBendOnly ? " [参考]" : ""}`, ratio: slsP.crack_width_mm / slsP.allowable_crack_width_mm, ok: slsP.ok_crack },
      ...(slsN ? [{ label: `負曲げひび割れ幅 (w / wa)${isBendOnly ? " [参考]" : ""}`, ratio: slsN.crack_width_mm / slsN.allowable_crack_width_mm, ok: slsN.ok_crack }] : []),
      { label: `活荷重たわみ (δL / δa)${isBendOnly ? " [参考]" : ""}`, ratio: df.ratio, ok: df.ok },
    ];

    $("checkBarsWrap").innerHTML = items.map((it) => {
      const pct = Math.min(100, it.ratio * 100);
      const color = !it.ok ? "#dc2626" : (it.ratio > 0.85 ? "#d97706" : "#137f4b");
      return `
        <div>
          <div class="bar-item-head">
            <span>${it.label}</span>
            <strong>${(it.ratio * 100).toFixed(1)}% ${badgeHtml(it.ok)}</strong>
          </div>
          <div class="bar-track"><div class="bar-fill" style="width:${pct}%; background:${color};"></div></div>
        </div>
      `;
    }).join("");
  }

  function renderChecksTables(data) {
    const isBendOnly = (data.summary.check_scope || data.config.check_scope) === "BENDING_ONLY";
    const refTag = isBendOnly ? ` <span class="pill">参考 (判定対象外)</span>` : "";
    const bends = [data.bending.pos_fiber, data.bending.pos_block, data.bending.neg_fiber, data.bending.neg_block].filter(Boolean);
    const sh = data.shear;
    const slsList = [data.serviceability.pos, data.serviceability.neg].filter(Boolean);

    let html = `<h4 style="margin:4px 0 6px; font-size:12px;">終局曲げ照査 (ファイバー法 / 等価応力ブロック法)</h4>
      <table class="data-table"><thead><tr><th>ケース</th><th>手法</th><th class="num">|Md| (kN·m)</th><th class="num">Mud (kN·m)</th><th class="num">x (mm)</th><th class="num">照査比</th><th class="num">pt / 0.75ptb</th><th>判定</th></tr></thead><tbody>`;
    for (const b of bends) {
      html += `<tr><td>${b.direction}</td><td>${b.method}</td><td class="num">${b.m_d_knm.toFixed(1)}</td><td class="num">${b.m_ud_knm.toFixed(1)}</td><td class="num">${b.neutral_axis_x_mm.toFixed(1)}</td><td class="num">${b.ratio.toFixed(3)}</td><td class="num">${b.pt.toFixed(4)} / ${(0.75 * b.ptb).toFixed(4)}</td><td>${badgeHtml(b.ok && b.pt_ok)}</td></tr>`;
    }
    html += `</tbody></table>`;

    html += `<h4 style="margin:14px 0 6px; font-size:12px;">せん断照査 (${sh.code})${refTag}</h4>
      <table class="data-table"><thead><tr><th>項目</th><th class="num">作用 / 実際値</th><th class="num">耐力 / 規定値</th><th>判定</th></tr></thead><tbody>
      <tr><td>せん断耐力 (Vcd=${sh.v_cd_kn.toFixed(1)} + Vsd=${sh.v_sd_kn.toFixed(1)} kN)</td><td class="num">${sh.v_design_demand_kn.toFixed(1)} kN</td><td class="num">${sh.v_ud_kn.toFixed(1)} kN</td><td>${badgeHtml(sh.ok_strength)}</td></tr>
      <tr><td>斜め圧縮破壊上限 Vwcd</td><td class="num">${sh.v_design_demand_kn.toFixed(1)} kN</td><td class="num">${sh.v_wcd_kn.toFixed(1)} kN</td><td>${badgeHtml(sh.ok_web_crush)}</td></tr>
      <tr><td>スターラップ間隔 (${sh.stirrup_bar}×${sh.stirrup_legs}本組, pw=${(sh.pw_actual * 100).toFixed(3)}%)</td><td class="num">${sh.stirrup_spacing_mm} mm</td><td class="num">&le; ${sh.max_spacing_by_detail_mm.toFixed(1)} mm</td><td>${badgeHtml(sh.ok_detailing)}</td></tr>
      </tbody></table>`;

    html += `<h4 style="margin:14px 0 6px; font-size:12px;">使用限界状態 (限界状態1: 応力度・ひび割れ幅)${refTag}</h4>
      <table class="data-table"><thead><tr><th>ケース</th><th class="num">σc / σca (MPa)</th><th class="num">σs / σsa (MPa)</th><th class="num">w / wa (mm)</th><th>判定</th></tr></thead><tbody>`;
    for (const s of slsList) {
      html += `<tr><td>${s.direction}</td><td class="num">${s.sigma_c_mpa.toFixed(2)} / ${s.sigma_ca_mpa.toFixed(1)}</td><td class="num">${s.sigma_s_mpa.toFixed(1)} / ${s.sigma_sa_mpa.toFixed(1)}</td><td class="num">${s.crack_width_mm.toFixed(3)} / ${s.allowable_crack_width_mm.toFixed(3)}</td><td>${badgeHtml(s.ok)}</td></tr>`;
    }
    html += `</tbody></table>`;
    $("checksTableWrap").innerHTML = html;

    let dHtml = `<table class="data-table"><thead><tr><th>細目項目</th><th class="num">実際値</th><th class="num">規定値</th><th>判定</th></tr></thead><tbody>`;
    for (const d of data.detailing) {
      dHtml += `<tr><td>${d.name}</td><td class="num">${d.actual.toFixed(1)} ${d.unit}</td><td class="num">${d.operator} ${d.limit.toFixed(1)} ${d.unit}</td><td>${badgeHtml(d.ok)}</td></tr>`;
    }
    dHtml += `</tbody></table>`;
    $("detailingTableWrap").innerHTML = dHtml;

    const an = data.anchorage;
    $("anchorageBox").innerHTML = `
      <strong>付着・定着・標準フック (${an.main_bar}, φ=${an.main_bar_dia_mm}mm)</strong><br/>
      ・基本定着長 <strong>ld = ${an.basic_dev_length_ld_mm} mm</strong> (fbod=${an.f_bod_mpa} MPa, α=${an.alpha_confine}, kc=${an.kc})<br/>
      ・圧縮定着長: フック無 ${an.comp_dev_length_mm} mm / フック有 ${an.comp_dev_with_hook_mm} mm<br/>
      ・主鉄筋半円形フック: 内半径 ${an.main_hook_radius_mm} mm, 延長 ${an.main_hook_ext_mm} mm<br/>
      ・スターラップ (${an.stirrup_bar}) 直角フック: 内半径 ${an.stirrup_hook_radius_mm} mm, 延長 ${an.stirrup_hook_ext_mm} mm
    `;
  }

  function buildLineChartSvg(opts) {
    const { width = 880, height = 210, x, series, supports = [], title, yLabel, invertY = false, limitLine = null, onHoverId } = opts;
    const padL = 68, padR = 24, padT = 26, padB = 28;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;
    const xMin = x[0], xMax = x[x.length - 1] || 1;
    let yMin = 0, yMax = 0;
    series.forEach((s) => {
      s.y.forEach((v) => {
        if (v < yMin) yMin = v;
        if (v > yMax) yMax = v;
      });
    });
    if (limitLine && limitLine.val > yMax) yMax = limitLine.val * 1.1;
    if (yMax === yMin) { yMax += 1; yMin -= 1; }
    const margin = (yMax - yMin) * 0.1;
    yMin -= margin; yMax += margin;

    const sx = (v) => padL + ((v - xMin) / (xMax - xMin)) * plotW;
    const sy = (v) => invertY
      ? padT + ((v - yMin) / (yMax - yMin)) * plotH
      : padT + plotH - ((v - yMin) / (yMax - yMin)) * plotH;

    let svg = `<rect x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="#fcfdff" stroke="#e2e8f0" stroke-width="1"/>`;
    for (let i = 0; i <= 4; i++) {
      const yv = yMin + ((yMax - yMin) * i) / 4;
      const py = sy(yv);
      svg += `<line x1="${padL}" y1="${py}" x2="${padL + plotW}" y2="${py}" stroke="#e2e8f0" stroke-dasharray="3,3"/>`;
      svg += `<text x="${padL - 6}" y="${py + 3.5}" text-anchor="end" font-size="10" fill="#64748b">${yv.toFixed(0)}</text>`;
    }
    const y0 = sy(0);
    if (y0 >= padT && y0 <= padT + plotH) {
      svg += `<line x1="${padL}" y1="${y0}" x2="${padL + plotW}" y2="${y0}" stroke="#475569" stroke-width="1"/>`;
    }
    supports.forEach((sp) => {
      const px = sx(sp);
      svg += `<line x1="${px}" y1="${padT}" x2="${px}" y2="${padT + plotH}" stroke="#94a3b8" stroke-dasharray="4,3"/>`;
      svg += `<text x="${px}" y="${height - 8}" text-anchor="middle" font-size="9.5" fill="#64748b">${sp.toFixed(0)}m</text>`;
    });
    if (limitLine) {
      const ly = sy(limitLine.val);
      svg += `<line x1="${padL}" y1="${ly}" x2="${padL + plotW}" y2="${ly}" stroke="#dc2626" stroke-width="1.3" stroke-dasharray="5,4"/>`;
      svg += `<text x="${padL + plotW - 4}" y="${ly - 4}" text-anchor="end" font-size="10" fill="#dc2626" font-weight="700">${limitLine.label}</text>`;
    }
    series.forEach((s) => {
      const pts = x.map((xv, i) => `${sx(xv).toFixed(1)},${sy(s.y[i]).toFixed(1)}`).join(" ");
      svg += `<polyline points="${pts}" fill="none" stroke="${s.color}" stroke-width="${s.lw || 1.8}" ${s.dash ? `stroke-dasharray="${s.dash}"` : ""}/>`;
    });

    svg += `<text x="${padL}" y="16" font-size="11.5" font-weight="700" fill="#16325c">${title}</text>`;
    svg += `<text x="14" y="${padT + plotH / 2}" text-anchor="middle" font-size="10" fill="#475569" transform="rotate(-90 14 ${padT + plotH / 2})">${yLabel}</text>`;
    svg += `<line class="crosshair" x1="0" y1="${padT}" x2="0" y2="${padT + plotH}" stroke="#1d5fd1" stroke-width="1" stroke-dasharray="2,2" visibility="hidden"/>`;

    return `<svg class="interactive-chart" data-chart="${onHoverId || ""}" data-padl="${padL}" data-plotw="${plotW}" width="100%" viewBox="0 0 ${width} ${height}">${svg}</svg>`;
  }

  function renderDiagrams(data) {
    const ana = data.analysis;
    const df = data.serviceability.deflection;
    $("bmdSvgWrap").innerHTML = buildLineChartSvg({
      title: "曲げモーメント図 BMD (ULS包絡線: 下側引張が正)",
      yLabel: "M (kN·m)",
      x: ana.x_m,
      supports: ana.support_positions_m,
      invertY: true,
      onHoverId: "bmd",
      series: [
        { y: ana.m_uls_max, color: "#1d5fd1", lw: 2 },
        { y: ana.m_uls_min, color: "#dc2626", lw: 1.8, dash: "5,3" },
      ],
    });
    $("sfdSvgWrap").innerHTML = buildLineChartSvg({
      title: "せん断力図 SFD (ULS包絡線)",
      yLabel: "V (kN)",
      x: ana.x_m,
      supports: ana.support_positions_m,
      invertY: false,
      onHoverId: "sfd",
      series: [
        { y: ana.v_uls_max, color: "#137f4b", lw: 1.8 },
        { y: ana.v_uls_min, color: "#d97706", lw: 1.6, dash: "5,3" },
      ],
    });
    $("deflSvgWrap").innerHTML = buildLineChartSvg({
      title: "鉛直たわみ図 (紫: 活荷重 δL / 茶破線: SLS全荷重)",
      yLabel: "δ (mm)",
      x: ana.x_m,
      supports: ana.support_positions_m,
      invertY: true,
      onHoverId: "defl",
      limitLine: { val: df.delta_limit_mm, label: `許容たわみ ${df.delta_limit_mm.toFixed(1)}mm` },
      series: [
        { y: ana.deflection_live_mm, color: "#7c3aed", lw: 2 },
        { y: ana.deflection_sls_mm, color: "#8c564b", lw: 1.5, dash: "5,3" },
      ],
    });

    document.querySelectorAll("#tab-diagrams svg.interactive-chart").forEach((svgEl) => {
      svgEl.addEventListener("mousemove", (ev) => {
        const rect = svgEl.getBoundingClientRect();
        const padL = parseFloat(svgEl.dataset.padl);
        const plotW = parseFloat(svgEl.dataset.plotw);
        const vbW = svgEl.viewBox.baseVal.width;
        const relX = ((ev.clientX - rect.left) / rect.width) * vbW;
        const frac = Math.max(0, Math.min(1, (relX - padL) / plotW));
        const idx = Math.min(ana.x_m.length - 1, Math.round(frac * (ana.x_m.length - 1)));
        const xVal = ana.x_m[idx];

        $("diagramReadout").textContent =
          `x = ${xVal.toFixed(2)} m | M_max = ${ana.m_uls_max[idx].toFixed(1)} / M_min = ${ana.m_uls_min[idx].toFixed(1)} kN·m | V = ${ana.v_uls_max[idx].toFixed(1)} kN | δL = ${ana.deflection_live_mm[idx].toFixed(2)} mm`;

        document.querySelectorAll("#tab-diagrams .crosshair").forEach((line) => {
          line.setAttribute("x1", relX);
          line.setAttribute("x2", relX);
          line.setAttribute("visibility", "visible");
        });
      });
    });
  }

  function renderMphiSvg(data) {
    const mp = data.bending.m_phi_pos;
    const mn = data.bending.m_phi_neg;
    const bp = data.bending.pos_fiber;
    const bn = data.bending.neg_fiber;

    const W = 520, H = 300, padL = 65, padR = 20, padT = 20, padB = 38;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const allPhi = [...mp.phi, ...(mn.phi || [])];
    const allM = [...mp.m, ...(mn.m || []), bp.m_d_knm, bn ? bn.m_d_knm : 0];
    const maxPhi = Math.max(...allPhi, 0.001) * 1.05;
    const maxM = Math.max(...allM, 100) * 1.1;

    const sx = (v) => padL + (v / maxPhi) * plotW;
    const sy = (v) => padT + plotH - (v / maxM) * plotH;

    let svg = `<rect x="${padL}" y="${padT}" width="${plotW}" height="${plotH}" fill="#fcfdff" stroke="#e2e8f0"/>`;
    for (let i = 0; i <= 4; i++) {
      const mv = (maxM * i) / 4;
      const py = sy(mv);
      svg += `<line x1="${padL}" y1="${py}" x2="${padL + plotW}" y2="${py}" stroke="#e2e8f0" stroke-dasharray="3,3"/>`;
      svg += `<text x="${padL - 6}" y="${py + 3.5}" text-anchor="end" font-size="10" fill="#64748b">${mv.toFixed(0)}</text>`;
    }
    const ptsP = mp.phi.map((p, i) => `${sx(p).toFixed(1)},${sy(mp.m[i]).toFixed(1)}`).join(" ");
    svg += `<polyline points="${ptsP}" fill="none" stroke="#1d5fd1" stroke-width="2.2"/>`;
    svg += `<line x1="${padL}" y1="${sy(bp.m_d_knm)}" x2="${padL + plotW}" y2="${sy(bp.m_d_knm)}" stroke="#1d5fd1" stroke-dasharray="5,4"/>`;

    if (mn.phi && mn.phi.length > 0 && bn) {
      const ptsN = mn.phi.map((p, i) => `${sx(p).toFixed(1)},${sy(mn.m[i]).toFixed(1)}`).join(" ");
      svg += `<polyline points="${ptsN}" fill="none" stroke="#dc2626" stroke-width="2.2"/>`;
      svg += `<line x1="${padL}" y1="${sy(bn.m_d_knm)}" x2="${padL + plotW}" y2="${sy(bn.m_d_knm)}" stroke="#dc2626" stroke-dasharray="5,4"/>`;
    }
    svg += `<text x="${padL + plotW / 2}" y="${H - 8}" text-anchor="middle" font-size="10.5" fill="#475569">曲率 φ (1/m)</text>`;
    svg += `<text x="14" y="${padT + plotH / 2}" text-anchor="middle" font-size="10.5" fill="#475569" transform="rotate(-90 14 ${padT + plotH / 2})">曲げモーメント M (kN·m)</text>`;
    $("mphiSvgWrap").innerHTML = `<svg width="100%" viewBox="0 0 ${W} ${H}">${svg}</svg>`;
  }

  function renderTheoryGuide(data) {
    const cfg = data.config;
    const f = cfg.factors;
    const bp = data.bending.pos_fiber;
    const sh = data.shear;
    const sls = data.serviceability.pos;
    const isJra = cfg.code === "JRA";

    $("theoryGuide").innerHTML = `
      <div class="formula-card">
        <h4>1. 設計断面力 (2D骨組FEM + 荷重係数)</h4>
        <div class="formula-expr">ULS: Md = γa · (γfd1·M_self + γfd2·M_dead2 + γfl·M_live)</div>
        <div>現在設定: γa=${f.gamma_a}, γfd1=${f.gamma_fd1}, γfl=${f.gamma_fl} → 最大正曲げ <strong>${bp.m_d_knm.toFixed(1)} kN·m</strong></div>
      </div>
      <div class="formula-card">
        <h4>2. 終局曲げ耐力 (${isJra ? "道路橋示方書 III編" : "コンクリート標準示方書"})</h4>
        <div class="formula-expr">${isJra
          ? "Mud = φb · Mu (放物線-直線曲線 σc_max=0.85·f'ck, εcu=0.0035)"
          : "Mud = Mu / γb (f'cd=f'ck/γc, k1=min(1-0.003f'ck, 0.85))"}</div>
        <div>ファイバー法中立軸 x=${bp.neutral_axis_x_mm} mm → Mu=${bp.m_u_knm.toFixed(1)} kN·m → <strong>Mud=${bp.m_ud_knm.toFixed(1)} kN·m</strong> (照査比 ${bp.ratio.toFixed(3)})</div>
      </div>
      <div class="formula-card">
        <h4>3. せん断耐力 (${isJra ? "道示 Sc + Ss" : "JSCE Vcd + Vsd"})</h4>
        <div class="formula-expr">${isJra
          ? "Vud = φs · (cc·ce·cpt·τc·bw·d + Aw·σsy·d·(sinθ+cosθ)/(1.15a))"
          : "Vud = βd·βp·βn·fvcd·bw·d/γbc + Aw·fwyd·(sinα+cosα)·z/(s·γbs)"}</div>
        <div>コンクリート負担 <strong>${sh.v_cd_kn.toFixed(1)} kN</strong> + スターラップ負担 <strong>${sh.v_sd_kn.toFixed(1)} kN</strong> = <strong>${sh.v_ud_kn.toFixed(1)} kN</strong> (斜め圧縮上限 ${sh.v_wcd_kn.toFixed(1)} kN)</div>
      </div>
      <div class="formula-card">
        <h4>4. 使用限界状態 (弾性応力度・曲げひび割れ幅)</h4>
        <div class="formula-expr">w = 1.1·k1·k2·k3·{4c + 0.7(cs - φ)}·(σse/Es + ε'csd) ≤ wa</div>
        <div>正曲げ: σc=${sls.sigma_c_mpa} MPa (≤${sls.sigma_ca_mpa}), σs=${sls.sigma_s_mpa} MPa (≤${sls.sigma_sa_mpa}), <strong>w=${sls.crack_width_mm} mm ≤ wa=${sls.allowable_crack_width_mm} mm</strong></div>
      </div>
    `;
  }

  function getUnifiedCompareItems() {
    const fromProjects = projects
      .filter((p) => p.result)
      .map((p) => ({
        kind: "project",
        id: p.id,
        name: p.name,
        checked: p.checked !== false,
        result: p.result,
      }));
    const fromExtras = compareExtras.map((e) => ({
      kind: "extra",
      id: e.id,
      name: e.name,
      checked: e.checked !== false,
      result: e.result,
    }));
    const all = [...fromProjects, ...fromExtras];
    const checkedItems = sortByName(all.filter((it) => it.checked));
    const uncheckedItems = sortByName(all.filter((it) => !it.checked));
    return { all, checkedItems, uncheckedItems, ordered: [...checkedItems, ...uncheckedItems] };
  }

  function renderCompareTab() {
    const { checkedItems, ordered } = getUnifiedCompareItems();
    $("compareCount").textContent = checkedItems.length;
    if (!ordered.length) {
      $("compareTableWrap").innerHTML = `<p class="hint">比較対象がありません。プロジェクトを保存すると自動反映されます。また、「ファイルから一括追加」やヘッダーの「比較に追加」でも追加できます。</p>`;
      $("compareBmdWrap").innerHTML = "";
      return;
    }

    let html = `<table class="data-table"><thead><tr>
      <th style="width:34px;">比較</th><th>案</th><th>照査範囲</th><th class="num">桁高 (mm)</th><th class="num">コンクリート (m³)</th>
      <th class="num">Md(+) (kN·m)</th><th class="num">Md(-) (kN·m)</th>
      <th class="num">正曲げ比</th><th class="num">負曲げ比</th><th class="num">せん断比</th>
      <th class="num">δL (mm)</th><th>曲げ+細目</th><th>総合判定</th>
    </tr></thead><tbody>`;

    ordered.forEach((it) => {
      const r = it.result;
      const c = r.config;
      const scope = (r.summary.check_scope || c.check_scope || "ALL") === "BENDING_ONLY" ? "曲げのみ" : "全項目";
      const hStr = c.bridge.variable_depth && c.bridge.h_support ? `${c.section.h}~${c.bridge.h_support}` : `${c.section.h}`;
      const bp = r.bending.pos_fiber;
      const bn = r.bending.neg_fiber;
      const checkedIdx = checkedItems.indexOf(it);
      const color = it.checked ? COMPARE_COLORS[checkedIdx % COMPARE_COLORS.length] : "#94a3b8";
      html += `<tr class="${it.checked ? "" : "compare-unchecked"}">
        <td><input type="checkbox" class="compare-chk" data-kind="${it.kind}" data-id="${it.id}" ${it.checked ? "checked" : ""} /></td>
        <td><span style="display:inline-block;width:10px;height:10px;border-radius:2px;background:${color};margin-right:6px;"></span>${it.name}</td>
        <td>${scope}</td>
        <td class="num">${hStr}</td>
        <td class="num">${r.summary.total_concrete_volume_m3.toFixed(1)}</td>
        <td class="num">${r.analysis.max_pos_moment_uls.toFixed(0)}</td>
        <td class="num">${Math.abs(r.analysis.max_neg_moment_uls).toFixed(0)}</td>
        <td class="num">${bp.ratio.toFixed(3)}</td>
        <td class="num">${bn ? bn.ratio.toFixed(3) : "—"}</td>
        <td class="num">${r.shear.shear_ratio.toFixed(3)}</td>
        <td class="num">${r.serviceability.deflection.delta_live_mm.toFixed(1)}</td>
        <td>${badgeHtml(r.summary.ok_bending_uls && r.summary.ok_detailing)}</td>
        <td>${badgeHtml(r.summary.ok_all)}</td>
      </tr>`;
    });
    html += `</tbody></table>`;
    $("compareTableWrap").innerHTML = html;

    document.querySelectorAll(".compare-chk").forEach((chk) => {
      chk.addEventListener("change", () => {
        const { kind, id } = chk.dataset;
        if (kind === "project") {
          const p = projects.find((x) => x.id === id);
          if (p) p.checked = chk.checked;
        } else {
          const e = compareExtras.find((x) => x.id === id);
          if (e) e.checked = chk.checked;
        }
        renderCompareTab();
      });
    });

    if (!checkedItems.length) {
      $("compareBmdWrap").innerHTML = `<p class="hint">比較チェックが付いている案がありません。</p>`;
      return;
    }

    const multiSpan = checkedItems.filter((it) => it.result.config.bridge.spans.length > 1);
    const targetList = multiSpan.length > 0 ? multiSpan : checkedItems;
    const xBase = targetList[0].result.analysis.x_m;
    const series = targetList.map((it) => ({
      y: it.result.analysis.m_uls_max,
      color: COMPARE_COLORS[checkedItems.indexOf(it) % COMPARE_COLORS.length],
      lw: 1.9,
    }));
    $("compareBmdWrap").innerHTML = buildLineChartSvg({
      title: "比較案の曲げモーメント分布 (BMD ULS最大) 重ね合わせ",
      yLabel: "M (kN·m)",
      x: xBase,
      supports: targetList[0].result.analysis.support_positions_m,
      invertY: true,
      series,
    });
  }

  function downloadText(filename, text, mime = "text/plain;charset=utf-8") {
    const blob = new Blob([text], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  }

  function sanitizeFilename(name) {
    return String(name || "rc_bridge")
      .replace(/[\\/:*?"<>|]/g, "_")
      .trim() || "rc_bridge";
  }

  /* .json または .md (計算書) テキストから設計設定オブジェクトを抽出 */
  function extractConfigFromFileText(text, filename) {
    const trimmed = String(text || "").trim();
    const m = trimmed.match(/<!--\s*RC_BRIDGE_CONFIG_JSON:\s*(\{[\s\S]*?\})\s*-->/);
    if (m) {
      return JSON.parse(m[1]);
    }
    if (trimmed.startsWith("{")) {
      const parsed = JSON.parse(trimmed);
      return parsed.config && parsed.config.section ? parsed.config : parsed;
    }
    throw new Error(`「${filename}」から設計設定を読み取れませんでした (.json または本アプリ出力の .md に対応)。`);
  }

  async function init() {
    fillRebarSelect("bot_bar", "D35");
    fillRebarSelect("top_bar", "D35");
    fillRebarSelect("stirrup_bar", "D16");

    // タブ切替
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
        document.querySelectorAll(".tab-content").forEach((c) => c.classList.remove("active"));
        btn.classList.add("active");
        $(btn.dataset.tab).classList.add("active");
      });
    });

    // サイドバー内のあらゆる変更を検知 -> 断面・橋梁を即時反映し、照査結果は非表示＋未保存マーク
    const sidebar = $("controlSidebar");
    sidebar.addEventListener("input", () => onFormChanged(true));
    sidebar.addEventListener("change", () => onFormChanged(true));

    $("btnCalculate").addEventListener("click", runCalculation);

    // 未保存警告モーダル
    $("modalBtnSaveContinue").addEventListener("click", async () => {
      await saveCurrentProject();
      $("unsavedModal").classList.add("hidden");
      const act = pendingAction;
      pendingAction = null;
      pendingCancel = null;
      if (act) act();
    });
    $("modalBtnDiscardContinue").addEventListener("click", () => {
      setDirty(false);
      $("unsavedModal").classList.add("hidden");
      const act = pendingAction;
      pendingAction = null;
      pendingCancel = null;
      if (act) act();
    });
    $("modalBtnCancel").addEventListener("click", () => {
      $("unsavedModal").classList.add("hidden");
      const cancelFn = pendingCancel;
      pendingAction = null;
      pendingCancel = null;
      if (cancelFn) cancelFn();
    });

    // コピー作成 (名前を付けて保存) モーダル
    const openSaveAs = () => {
      const baseName = $("project_name").value.trim() || "プロジェクト";
      $("saveAsNameInput").value = `${baseName} (コピー)`;
      $("saveAsModal").classList.remove("hidden");
      $("saveAsNameInput").focus();
      $("saveAsNameInput").select();
    };
    $("saveAsConfirmBtn").addEventListener("click", async () => {
      const newName = $("saveAsNameInput").value.trim();
      if (!newName) return;
      $("saveAsModal").classList.add("hidden");
      await saveAsNewProject(newName);
    });
    $("saveAsCancelBtn").addEventListener("click", () => {
      $("saveAsModal").classList.add("hidden");
    });

    // 保存 (ヘッダー & サイドバー共通)
    $("btnSaveProject").addEventListener("click", saveCurrentProject);
    $("btnSidebarSave").addEventListener("click", saveCurrentProject);
    $("btnSidebarSaveAs").addEventListener("click", openSaveAs);

    // ヘッダー: プロジェクト選択 (未保存時は警告モーダル)
    $("projectSelect").addEventListener("change", () => {
      const targetId = $("projectSelect").value;
      if (!targetId) {
        $("projectSelect").value = activeProjectId || "";
        return;
      }
      const found = projects.find((p) => p.id === targetId);
      if (!found) return;
      guardUnsaved(
        () => loadProjectIntoEditor(found),
        () => { $("projectSelect").value = activeProjectId || ""; }
      );
    });

    // サイドバー: 新規作成 (未保存時は警告モーダル)
    $("btnNewProject").addEventListener("click", () => {
      guardUnsaved(() => {
        activeProjectId = null;
        $("project_name").value = `新規プロジェクト ${projects.length + 1}`;
        onFormChanged(false);
        setDirty(false);
        refreshProjectSelect();
      });
    });

    // サイドバー: プリセットから新規プロジェクト作成 (未保存時は警告モーダル)
    $("btnCreateFromPreset").addEventListener("click", () => {
      const pid = $("presetTemplateSelect").value;
      if (!pid) {
        showError("作成元となるプリセットを選択してください。");
        return;
      }
      const found = presetTemplates.find((p) => p.id === pid);
      if (!found) return;
      guardUnsaved(async () => {
        const cfgCopy = JSON.parse(JSON.stringify(found.config));
        const projName = found.label || cfgCopy.project_name;
        cfgCopy.project_name = projName;
        const id = `proj_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
        let res = null;
        try {
          res = await apiCalculate(cfgCopy);
        } catch (err) {
          showError(err.message);
        }
        const newProj = { id, name: projName, config: cfgCopy, result: res, checked: true };
        projects.push(newProj);
        loadProjectIntoEditor(newProj);
        renderCompareTab();
      });
    });

    // サイドバー: 単一ファイル読込 (.json / .md) (未保存時は警告モーダル)
    $("btnLoadSingleFile").addEventListener("click", () => {
      guardUnsaved(() => {
        $("singleFileInput").value = "";
        $("singleFileInput").click();
      });
    });
    $("singleFileInput").addEventListener("change", async (ev) => {
      const file = ev.target.files && ev.target.files[0];
      if (!file) return;
      showError("");
      try {
        const text = await file.text();
        const cfg = extractConfigFromFileText(text, file.name);
        const id = `proj_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
        let res = null;
        try {
          res = await apiCalculate(cfg);
        } catch (err) {
          showError(err.message);
        }
        const newProj = { id, name: cfg.project_name || file.name, config: cfg, result: res, checked: true };
        projects.push(newProj);
        loadProjectIntoEditor(newProj);
        renderCompareTab();
      } catch (err) {
        showError(err.message);
      }
    });

    $("btnResetFactors").addEventListener("click", () => {
      const code = $("code").value;
      applyFactorsToForm(factorPresets[code]);
      onFormChanged(true);
    });

    // ヘッダー: コピーを比較に追加 (未計算なら自動計算してからスナップショットを追加)
    $("btnAddCompare").addEventListener("click", async () => {
      if (!currentResult) {
        await runCalculation();
      }
      if (!currentResult) return;
      const snap = JSON.parse(JSON.stringify(currentResult));
      const eid = `extra_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
      compareExtras.push({
        id: eid,
        name: `${snap.config.project_name} (比較コピー)`,
        result: snap,
        checked: true,
      });
      renderCompareTab();
    });

    // 比較タブ: 複数ファイル一括追加 (.json / .md)
    $("btnLoadCompareFiles").addEventListener("click", () => {
      $("compareFilesInput").value = "";
      $("compareFilesInput").click();
    });
    $("compareFilesInput").addEventListener("change", async (ev) => {
      const files = Array.from(ev.target.files || []);
      if (!files.length) return;
      showError("");
      const btn = $("btnLoadCompareFiles");
      btn.disabled = true;
      btn.textContent = "読込・解析中...";
      try {
        const configs = await Promise.all(
          files.map(async (f) => extractConfigFromFileText(await f.text(), f.name))
        );
        const results = await apiCompareConfigs(configs);
        results.forEach((r, idx) => {
          const eid = `extra_${Date.now()}_${idx}_${Math.random().toString(36).slice(2, 6)}`;
          compareExtras.push({
            id: eid,
            name: r.config.project_name || files[idx].name,
            result: r,
            checked: true,
          });
        });
        renderCompareTab();
      } catch (err) {
        showError(err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "ファイルから一括追加 (.json / .md)";
      }
    });

    $("btnClearCompare").addEventListener("click", () => {
      compareExtras = [];
      renderCompareTab();
    });

    $("btnDownloadMd").addEventListener("click", () => {
      if (!currentResult) {
        showError("計算書をダウンロードする前に「設計計算を実行」を押してください。");
        return;
      }
      const base = sanitizeFilename(currentResult.config.project_name);
      downloadText(`${base}_計算書.md`, currentResult.report_md, "text/markdown;charset=utf-8");
    });

    $("btnDownloadJson").addEventListener("click", () => {
      const cfg = currentResult ? currentResult.config : readFormConfig();
      const base = sanitizeFilename(cfg.project_name);
      downloadText(`${base}_条件.json`, JSON.stringify(cfg, null, 2), "application/json;charset=utf-8");
    });

    $("btnCopyMd").addEventListener("click", async () => {
      if (!currentResult) return;
      await navigator.clipboard.writeText(currentResult.report_md);
      $("btnCopyMd").textContent = "コピーしました";
      setTimeout(() => ($("btnCopyMd").textContent = "クリップボードにコピー"), 1500);
    });

    // ページ離脱時の未保存警告
    window.addEventListener("beforeunload", (ev) => {
      if (isDirty) {
        ev.preventDefault();
        ev.returnValue = "";
      }
    });

    // 初期表示: 断面・橋梁の可視化のみ即時描画し、照査結果は欄を残したまま非表示
    onFormChanged(false);
    setDirty(false);
    renderCompareTab();

    // バックエンド判定: ローカルサーバーならAPIから、GitHub Pages等ならPyodideからプリセットを取得
    const mode = await detectBackendMode();
    if (mode === "server") {
      const [fResp, pResp] = await Promise.all([fetch("/api/factors_preset"), fetch("/api/presets")]);
      factorPresets = await fResp.json();
      const pJson = await pResp.json();
      presetTemplates = pJson.presets || [];
      refreshPresetTemplateSelect();
      refreshProjectSelect();
    } else {
      refreshProjectSelect();
      try {
        const pyodide = await ensurePyodideReady();
        factorPresets = JSON.parse(pyodide.runPython("import json; json.dumps(web_api.get_factors_preset())"));
        presetTemplates = JSON.parse(pyodide.runPython("import json; json.dumps(web_api.get_presets(), ensure_ascii=False)"));
        refreshPresetTemplateSelect();
      } catch (err) {
        showError(`ブラウザPython(Pyodide)初期化エラー: ${err.message}`);
      }
    }
  }

  init();
})();
