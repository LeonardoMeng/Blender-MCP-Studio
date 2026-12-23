import { inspect, recordReview } from './assets.js';
const args = process.argv.slice(2);
try {
  if (args.length !== 1 && args.length !== 5)
    throw Error('Expected FILE [SHA256 approve|reject|revise REVIEWER REASON]');
  console.log(
    JSON.stringify(args.length === 1 ? await inspect(args[0]!) : await recordReview(args), null, 2),
  );
} catch (error) {
  console.error(error instanceof Error ? error.message : 'Review failed');
  process.exitCode = 1;
}
