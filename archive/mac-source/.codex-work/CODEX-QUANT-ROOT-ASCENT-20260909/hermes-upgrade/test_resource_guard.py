import unittest
from resource_guard import breach, GIB, COPY_LIMIT


class ResourceTests(unittest.TestCase):
    def sample(self, **changes):
        result = dict(disk_available=7*GIB, mem_available=2*GIB,
                      copy_logical=0, copy_allocated=0)
        result.update(changes)
        return result

    def test_allowed(self):
        self.assertIsNone(breach(self.sample()))

    def test_disk_floor(self):
        self.assertEqual(breach(self.sample(disk_available=6*GIB-1)), 'DISK_AVAILABLE_BELOW_6_GIB')

    def test_memory_floor(self):
        self.assertEqual(breach(self.sample(mem_available=GIB-1)), 'MEM_AVAILABLE_BELOW_1_GIB')

    def test_copy_headroom(self):
        self.assertEqual(breach(self.sample(copy_logical=COPY_LIMIT-50_000_000)), 'COPY_BUDGET_HEADROOM_REACHED')

    def test_allocated_headroom(self):
        self.assertEqual(breach(self.sample(copy_allocated=3*GIB-50_000_000)), 'ALLOCATED_COPY_BUDGET_HEADROOM_REACHED')

    def test_exact_floors_allowed(self):
        self.assertIsNone(breach(self.sample(disk_available=6*GIB, mem_available=GIB)))


if __name__ == '__main__':
    unittest.main()
