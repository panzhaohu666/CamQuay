// Use unsigned arithmetic so that ranges above 127.255.255.255 sort correctly.
export function ipv4Number(ip: string) {
  const parts = ip.split('.')
  if (parts.length !== 4 || parts.some((part) => !/^(0|[1-9]\d{0,2})$/.test(part) || +part > 255))
    return null
  return parts.reduce((sum, part) => sum * 256 + Number(part), 0)
}

export function ipv4Text(value: number) {
  return [24, 16, 8, 0].map((shift) => (value >>> shift) & 255).join('.')
}
