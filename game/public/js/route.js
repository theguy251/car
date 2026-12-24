// The road, for the browser. Keep in step with content/route.json, which the server uses.
export const STOPS = [
  ["Cape Town", 0], ["Worcester", 110], ["Laingsburg", 265], ["Beaufort West", 465], ["Colesberg", 780],
  ["Bloemfontein", 1005], ["Kroonstad", 1215], ["Johannesburg", 1400], ["Polokwane", 1720], ["Musina", 1930],
  ["Harare", 2510], ["Lusaka", 3000], ["Dodoma", 4650], ["Nairobi", 5350], ["Addis Ababa", 6950],
  ["Khartoum", 8300], ["Cairo", 10400],
].map(([name, km]) => ({ name, km }));
