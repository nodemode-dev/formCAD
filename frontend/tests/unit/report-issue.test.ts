import { describe, expect, it } from 'vitest';
import { issueAddress, readSections, reviewText } from '../../src/ui/report-issue';

const PRIVATE = ['Villa Rosenberg', 'Jane Doe', 'Riser North', 'Pump House', 'C:\\Users\\jane\\Villa.fcad', '/home/jane/weather', 'jane@example.org', '52.5163', '13.3777', '388123.4', 'Kitchen of Anna'];

function panel(): HTMLElement {
  const root = document.createElement('section');
  root.innerHTML = `
    <label class="cv-field"><span>Fault current (A)</span><input inputmode="decimal" value="1200"></label>
    <label class="cv-field"><span>Table name</span><input type="text" value="Villa Rosenberg"></label>
    <label class="cv-field"><span>Latitude (deg)</span><input inputmode="decimal" value="52.5163"></label>
    <label class="cv-field"><span>Network</span><select><option data-fixed="1">Storm</option></select></label>
    <label class="cv-field"><span>Panel</span><select><option>Riser North</option></select></label>
    <table><thead><tr><th>Circuit</th><th>Load W</th><th>Governing check</th><th>Room</th></tr></thead><tbody>
      <tr><td>Kitchen of Anna</td><td>2300</td><td>Voltage drop</td><td>Kitchen of Anna</td></tr>
      <tr><td>Pump House</td><td>4.5 kW</td><td>Bending at Pump House</td><td></td></tr></tbody></table>
    <div class="xw-line">Pump House: 16 mm², 63 A, 2.4 %</div>
    <div class="xw-line">C:\\Users\\jane\\Villa.fcad · 12 rows for Jane Doe</div>
    <div class="xw-line">Read from /home/jane/weather after 3 s</div>
    <div class="xw-line">Peak at (388123.4, 5819321.9): 40 l/s, ask jane@example.org</div>`;
  return root;
}

describe('the text of a review', () => {
  it('holds the numbers and results shown, and no name, path or place of the project', () => {
    const body = reviewText(readSections('Cable sizing', [panel()], ['Villa Rosenberg', 'Jane Doe', 'Riser North', 'Pump House', 'Kitchen of Anna']));
    for (const word of PRIVATE) expect(body, word).not.toContain(word);
    for (const word of ['Cable sizing', '| Fault current (A) | 1200 |', '| Network | Storm |', '2300', '4.5 kW', 'Voltage drop', '16 mm², 63 A, 2.4 %', '40 l/s', "An engineer's correction is welcome", '## Remarks and source']) expect(body).toContain(word);
  });

  it('stays under the length limit of the address and says that rows are missing there', () => {
    const rows = Array.from({ length: 900 }, (_, i) => [String(i + 1), `${i * 7} mm`]);
    const body = reviewText({ subject: 'Reinforcement', inputs: [], tables: [{ heads: ['Mark', 'Length'], rows }], lines: [] });
    const { url, shortened } = issueAddress('Review: Reinforcement', body, 2000);
    expect(shortened).toBe(true);
    expect(url.length).toBeLessThanOrEqual(2000);
    const sent = new URL(url).searchParams.get('body') ?? '';
    expect(sent).toMatch(/\d+ more rows were left out/);
    expect(sent).toContain('## Remarks and source');
    expect(issueAddress('Review', 'Ä'.repeat(5000), 2000).url.length).toBeLessThanOrEqual(2000);
  });
});
