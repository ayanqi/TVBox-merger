(() => {
  'use strict';
  // 修改说明：纯前端合并，支持多文件和网络地址，所有数据只在浏览器内处理。
  const $ = id => document.getElementById(id);
  const state = { output: null };
  $('subscription').href = new URL('merged.json', location.href).href;
  $('subscription').textContent = $('subscription').href;
  function normalize(value) {
    if (typeof value !== 'string') return '';
    const s = value.trim();
    try {
      const u = new URL(s);
      if (u.protocol === 'https:' || u.protocol === 'http:') {
        return `${u.protocol}//${u.host.toLowerCase()}${u.pathname.replace(/\/+$/, '') || '/'}${u.search}`;
      }
    } catch (_) {}
    return s.replace(/\/+$/, '');
  }
  function stable(value) {
    if (Array.isArray(value)) return '[' + value.map(stable).join(',') + ']';
    if (value && typeof value === 'object') return '{' + Object.keys(value).sort().map(k => JSON.stringify(k) + ':' + stable(value[k])).join(',') + '}';
    return JSON.stringify(value);
  }
  function identity(item, group) {
    if (typeof item === 'string') return 's:' + normalize(item);
    if (!item || typeof item !== 'object' || Array.isArray(item)) return 'v:' + stable(item);
    const fields = group === 'sites' ? ['api', 'url'] : ['url', 'api'];
    for (const field of fields) if (typeof item[field] === 'string' && item[field].trim()) return 'a:' + normalize(item[field]);
    if (group === 'sites' && item.key) return 'k:' + item.key;
    return 'v:' + stable(item);
  }
  function merge(configs) {
    const result = {}, seen = {}, removed = {};
    for (const config of configs) {
      if (!config || Array.isArray(config) || typeof config !== 'object') throw Error('JSON 顶层必须是对象');
      for (const [key, val] of Object.entries(config)) {
        if (Array.isArray(val)) {
          if (!(key in result)) { result[key] = []; seen[key] = new Set(); removed[key] = 0; }
          if (!Array.isArray(result[key])) continue;
          for (const item of val) {
            const id = identity(item, key);
            if (seen[key].has(id)) removed[key]++;
            else { seen[key].add(id); result[key].push(item); }
          }
        } else if (!(key in result) || result[key] === null || result[key] === '' || (result[key] && typeof result[key] === 'object' && !Object.keys(result[key]).length)) result[key] = val;
      }
    }
    return {result, removed};
  }
  function parse(text) {
    // 修改说明：先解析标准 JSON；容错支持注释和尾随逗号。
    text = text.replace(/^\uFEFF/, '');
    try { return JSON.parse(text); } catch (_) {}
    let out = '', quoted = false, escaped = false;
    for (let i = 0; i < text.length; i++) {
      const c = text[i];
      if (quoted) { out += c; if (escaped) escaped = false; else if (c === '\\') escaped = true; else if (c === '"') quoted = false; }
      else if (c === '"') { quoted = true; out += c; }
      else if (text.slice(i, i + 2) === '//') { while (i < text.length && text[i] !== '\n') i++; out += '\n'; }
      else if (text.slice(i, i + 2) === '/*') { const end = text.indexOf('*/', i + 2); if (end < 0) throw Error('未闭合的 JSON 注释'); i = end + 1; }
      else out += c;
    }
    return JSON.parse(out.replace(/,\s*([}\]])/g, '$1'));
  }
  $('merge').addEventListener('click', async () => {
    const button = $('merge'); button.disabled = true; $('download').disabled = true; state.output = null;
    const urls = [...new Set($('urls').value.split(/\r?\n/).map(s => s.trim()).filter(Boolean))];
    const files = [...$('files').files];
    const configs = [], errors = [];
    $('status').textContent = '正在读取配置…';
    try {
      for (const url of urls) {
        try {
          const u = new URL(url);
          if (!['http:', 'https:'].includes(u.protocol)) throw Error('只支持 HTTP(S)');
          const controller = new AbortController();
          const timer = setTimeout(() => controller.abort(), 15000);
          try {
            const response = await fetch(url, {signal: controller.signal});
            if (!response.ok) throw Error('HTTP ' + response.status);
            const text = await response.text();
            if (text.length > 10 * 1024 * 1024) throw Error('超过 10MB');
            configs.push(parse(text));
          } finally { clearTimeout(timer); }
        } catch (err) { errors.push(url + ': ' + err.message + '（可能是 CORS 限制）'); }
      }
      for (const file of files) {
        try { if (file.size > 10 * 1024 * 1024) throw Error('超过 10MB'); configs.push(parse(await file.text())); }
        catch (err) { errors.push(file.name + ': ' + err.message); }
      }
      if (!configs.length) throw Error('没有成功读取的配置，请添加地址或文件。');
      const {result, removed} = merge(configs);
      state.output = JSON.stringify(result, null, 2) + '\n';
      $('download').disabled = false;
      $('status').textContent = `成功合并 ${configs.length} 份配置；失败 ${errors.length} 份。`;
      $('summary').textContent = Object.entries(removed).map(([k, n]) => `${k}: 保留 ${result[k].length}，去重 ${n}`).join('\n') + (errors.length ? '\n\n读取失败：\n' + errors.join('\n') : '');
    } catch (err) { $('status').textContent = '合并失败：' + err.message; $('summary').textContent = errors.join('\n'); }
    finally { button.disabled = false; }
  });
  $('download').addEventListener('click', () => {
    if (!state.output) return;
    const blob = new Blob([state.output], {type:'application/json;charset=utf-8'});
    const url = URL.createObjectURL(blob), a = document.createElement('a');
    a.href = url; a.download = 'merged.json'; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  $('clear').addEventListener('click', () => { $('urls').value = ''; $('files').value = ''; $('summary').textContent = ''; $('status').textContent = '已清空'; $('download').disabled = true; state.output = null; });
})();
