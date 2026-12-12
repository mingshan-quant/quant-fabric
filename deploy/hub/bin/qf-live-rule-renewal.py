from hashlib import sha256
from pathlib import Path
import sys

reader = Path(__file__).with_name('horizon.py')
source = reader.read_bytes()
assert sha256(source).hexdigest() == '5309eb89e98768921474198d5c673615a3f9d253ab5c1e1173abb20bfe94ed28'
sys.path.insert(0, '/opt/quant-fabric/06_services/research-executor-v1/releases/r615-history-cold-acf533b1')
sys.argv = ['horizon.py', '/opt/quant-fabric/14_ledgers/research_live_consumer_v1', '--watchdog']
exec(compile(source, str(reader), 'exec'), {'__name__':'__main__'})
