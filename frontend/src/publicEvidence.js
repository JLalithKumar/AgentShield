const privateField = /^(?:authorization|cookie|setcookie|password|passphrase|pin|otp|secret|apikey|accesstoken|refreshtoken|sessiontoken|csrftoken|token|cvv|cardnumber|accountnumber|routingnumber|email|phonenumber|reasoning(?:content|trace|tokens)?|chainofthought|scratchpad|thinking|thoughts)$/i;

export function publicText(value) {
  if (value == null) return '';
  return String(value)
    .replace(/<(think|thinking|analysis|reasoning)\b[^>]*>[\s\S]*?(?:<\/\1\s*>|$)/gi, '[private reasoning omitted]')
    .replace(/\b(Bearer)\s+[^\s,;]+/gi, '$1 [REDACTED]')
    .replace(/(["']?\b(?:api[_-]?key|password|pin|otp|secret|(?:access[_-]?)?token)\b["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;\]}]+)/gi, '$1[REDACTED]');
}

export function publicEvidence(value) {
  if (Array.isArray(value)) return value.map(publicEvidence);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [
      key, privateField.test(key.replace(/[^a-z]/gi, '')) ? '[REDACTED]' : publicEvidence(item),
    ]));
  }
  return typeof value === 'string' ? publicText(value) : value;
}

export function publicJson(value, indent) {
  if (typeof value === 'string') {
    try {
      return JSON.stringify(publicEvidence(JSON.parse(value)), null, indent);
    } catch {
      return publicText(value);
    }
  }
  return JSON.stringify(publicEvidence(value), null, indent);
}
