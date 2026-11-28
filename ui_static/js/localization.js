(() => {
  const data = JSON.parse(document.getElementById('display-locale')?.textContent || '{}');
  let region = 'en-US';
  try {
    region = Intl.DateTimeFormat.supportedLocalesOf(data.region || region)[0] || region;
  } catch (error) {
    if (!(error instanceof RangeError)) throw error;
  }
  const messages = data.messages || {};
  const numbers = new Map();
  const dates = new Map();

  function translate(message, values) {
    const text = Object.hasOwn(messages, message) ? messages[message] : message;
    return values ? text.replace(/\{([a-z_]+)\}/gi, (match, key) =>
      Object.hasOwn(values, key) ? String(values[key]) : match) : text;
  }

  function number(value, maximumFractionDigits = 2, minimumFractionDigits = 0) {
    const key = maximumFractionDigits + ':' + minimumFractionDigits;
    if (!numbers.has(key)) {
      numbers.set(key, new Intl.NumberFormat(region, {
        maximumFractionDigits, minimumFractionDigits, useGrouping: false,
      }));
    }
    return numbers.get(key).format(value);
  }

  function date(value, options) {
    const key = JSON.stringify(options);
    if (!dates.has(key)) {
      try {
        dates.set(key, new Intl.DateTimeFormat(region, { ...options, calendar: 'gregory' }));
      } catch (error) {
        if (!(error instanceof RangeError) || !options.timeZone) throw error;
        dates.set(key, new Intl.DateTimeFormat(region, { ...options, timeZone: 'UTC', calendar: 'gregory' }));
      }
    }
    return dates.get(key).format(value);
  }

  window.sensoriusLocale = { region, translate, number, date };
})();
