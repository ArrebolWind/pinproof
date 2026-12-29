"""Tests of independent contact partitions, not tests of copper continuity."""
import unittest
from examples.compare_board_groups import differences, partition, pcb_groups
from pinproof.connect import connect
from pinproof.model import Circuit, Pin, Point, Sheet, Wire


def page(title, ref, label):
    a, b = Point(title, 0, 0), Point(title, 30, 0)
    pin = Pin(ref, "1", "", "", a)
    return Sheet(title, (pin,), (Wire(label, ((a, b),)),), ())


class ContactEvidence(unittest.TestCase):
    def test_two_no_net_contacts_are_independent(self):
        self.assertEqual(len(pcb_groups({("R1","1"):"", ("U1","2"):""})), 2)

    def test_cross_page_hypotheses_are_measured_separately(self):
        pages = (page("P1","R1","OUT"), page("P2","R2","OUT"))
        observed = {("R1","1"):"OUT",("R2","1"):"OUT"}
        target = pcb_groups(observed)
        local, shared = (partition(connect(Circuit("A",pages,mode)),observed) for mode in (False,True))
        self.assertEqual(differences(local[0],target), {"pcb_only_groups":1, "schematic_only_groups":2})
        self.assertEqual(shared[0],target)
        self.assertEqual(shared[1]["multi_page_groups"],1)
        self.assertEqual(shared[1]["multi_page_contacts"],2)

    def test_negative_control_checks_members_not_just_count(self):
        route = {("R1","1"):"A", ("R2","1"):"B", ("R3","1"):"A", ("R4","1"):"B"}
        changed = dict(route)
        changed["R1","1"], changed["R2","1"] = "B","A"
        self.assertEqual(differences(pcb_groups(route), pcb_groups(changed)),
                         {"pcb_only_groups":2, "schematic_only_groups":2})

    def test_label_conflict_is_not_hidden_by_matching_partition(self):
        board = {("TP1","1"):"V5"}
        view = connect(Circuit("P", (page("A","TP1","V3"),), True))
        groups, info = partition(view,board)
        self.assertEqual(groups,pcb_groups(board))
        self.assertEqual(info["name_disagreements"],1)
