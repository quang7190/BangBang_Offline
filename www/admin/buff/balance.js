export function setupBalance(api) {
  const byId = id => document.getElementById(`balance-${id}`);
  const panel = byId('panel'), form = byId('form'), tank = byId('tank');
  const kind = byId('kind'), index = byId('index'), fields = byId('fields');
  const save = byId('save'), reset = byId('reset'), reload = byId('reload');
  let authenticated = false, pending = false, epoch = 0;
  let catalog = null, current = null;

  function message(text, error = false) {
    const status = byId('status');
    status.textContent = text;
    status.classList.toggle('is-error', error);
  }

  function sync() {
    for (const control of [tank, kind, index]) control.disabled = !catalog || pending;
    for (const input of fields.querySelectorAll('input')) input.disabled = pending;
    save.disabled = reset.disabled = !current || pending;
    reload.disabled = !authenticated || pending;
  }

  function chooseIndex() {
    const stats = kind.value === 'tanks';
    const chosen = catalog.tanks.find(row => row.id === Number(tank.value));
    const levels = [1, 2, 3, 4, 5, 6];
    index.replaceChildren(...(stats
      ? levels.map(level => new Option(`Cấp ${level}`, level))
      : chosen.skills.map(skill => new Option(`${skill.label} · skill ${skill.id}`, skill.slot))));
    byId('index-label').textContent = stats ? 'Cấp tank' : 'Ô kỹ năng';
    byId('help').textContent = stats
      ? 'Chỉ số gốc ở cấp đã chọn, trước cường hóa và trang bị.'
      : '100% là gốc, 200% là gấp đôi. Trường lướt, niệm chiêu và hào quang hiện theo từng kỹ năng. Thời gian hiệu ứng chỉnh riêng cho khiên và khống chế.';
  }

  function render(reply) {
    current = reply;
    fields.replaceChildren(...reply.fields.map(field => {
      const label = document.createElement('label');
      label.textContent = field.label;
      const input = document.createElement('input');
      Object.assign(input, {type: 'number', name: field.key, required: true, step: '1',
        min: field.min, max: field.max, value: reply.values[field.key]});
      const initial = document.createElement('small');
      initial.className = 'muted';
      initial.textContent = `Gốc ${reply.defaults[field.key].toLocaleString('vi-VN')}`;
      label.append(input, initial);
      return label;
    }));
  }

  function selection() {
    return {tank: Number(tank.value), kind: kind.value, index: Number(index.value)};
  }

  async function load() {
    if (!authenticated || pending || !panel.open) return;
    const request = ++epoch;
    pending = true;
    current = null;
    fields.replaceChildren();
    message('Đang tải cấu hình…');
    sync();
    try {
      if (!catalog) {
        const reply = await api('balance/catalog');
        if (request !== epoch) return;
        catalog = reply;
        tank.replaceChildren(...catalog.tanks.map(row => new Option(row.name, row.id)));
        chooseIndex();
      }
      if (!index.value) {
        message('Tank này chưa có kỹ năng ở các ô E, Space hoặc R.');
        return;
      }
      const reply = await api(`balance?${new URLSearchParams(selection())}`);
      if (request !== epoch) return;
      render(reply);
      message('');
    } catch (error) {
      if (request === epoch) message(error.message, true);
    } finally {
      if (request === epoch) {
        pending = false;
        sync();
      }
    }
  }

  async function commit(values) {
    if (!authenticated || pending || !current) return;
    const request = ++epoch;
    pending = true;
    message('Đang lưu…');
    sync();
    try {
      const body = {...selection(), revision: current.revision, values};
      const reply = await api('balance', {method: 'POST', body});
      if (request !== epoch) return;
      render(reply);
      message('Đã lưu. Trận tiếp theo dùng thông số mới.');
    } catch (error) {
      if (request === epoch) message(error.message, true);
    } finally {
      if (request === epoch) {
        pending = false;
        sync();
      }
    }
  }

  panel.addEventListener('toggle', () => { if (!current) void load(); });
  for (const control of [tank, kind]) control.addEventListener('change', () => {
    chooseIndex();
    void load();
  });
  index.addEventListener('change', load);
  reload.addEventListener('click', load);
  reset.addEventListener('click', () => commit({}));
  form.addEventListener('submit', event => {
    event.preventDefault();
    const values = Object.fromEntries([...fields.querySelectorAll('input')].map(
      input => [input.name, input.valueAsNumber]));
    void commit(values);
  });
  sync();
  return value => {
    authenticated = value;
    epoch++;
    pending = false;
    current = null;
    catalog = null;
    fields.replaceChildren();
    sync();
    if (value) void load();
  };
}
