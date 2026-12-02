# -*- coding: utf-8 -*-
"""Unit test for election_rules.py."""

import datetime

from absl.testing import absltest
from absl.testing import parameterized
from civics_cdf_validator import loggers
from civics_cdf_validator import rules
from civics_cdf_validator.rulesets import election_rules
import freezegun
from lxml import etree
import networkx

_SUBTYPE_SCHEMA_TREE = etree.fromstring(b"""
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:complexType abstract="true" name="Contest"/>
  <xs:complexType name="BallotMeasureContest">
    <xs:complexContent>
      <xs:extension base="Contest"/>
    </xs:complexContent>
  </xs:complexType>
  <xs:complexType name="CandidateContest">
    <xs:complexContent>
      <xs:extension base="Contest"/>
    </xs:complexContent>
  </xs:complexType>
  <xs:complexType name="PartyContest">
    <xs:complexContent>
      <xs:extension base="Contest"/>
    </xs:complexContent>
  </xs:complexType>
  <xs:complexType name="RetentionContest">
    <xs:complexContent>
      <xs:extension base="BallotMeasureContest"/>
    </xs:complexContent>
  </xs:complexType>
</xs:schema>
""")


class PercentSumTest(parameterized.TestCase):

  def setUp(self):
    super(PercentSumTest, self).setUp()
    self.validator = election_rules.PercentSum(schema_tree=_SUBTYPE_SCHEMA_TREE)

  def test_contest_elements_succeeds(self):
    self.assertCountEqual(
        self.validator.elements(),
        [
            "Contest",
            "BallotMeasureContest",
            "CandidateContest",
            "PartyContest",
            "RetentionContest",
        ],
    )

  @parameterized.named_parameters(
      ("zero", "0.0", "0.0"),
      ("one_hundred", "60.0", "40.0"),
      ("just_below_one_hundred", "60.0", "39.9999995"),
      ("just_above_one_hundred", "60.0", "40.0000005"),
  )
  def test_percent_total_is_valid_succeeds(self, first_count, second_count):
    element_string = f"""
      <Contest>
        <BallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <OtherType>total-percent</OtherType>
              <Count>{first_count}</Count>
            </VoteCounts>
            <VoteCounts>
              <OtherType>total-percent</OtherType>
              <Count>{second_count}</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </BallotSelection>
      </Contest>
    """
    element = etree.fromstring(element_string)

    self.validator.check(element)

  @parameterized.named_parameters(
      ("just_above_zero", "0.0", "0.0000005"),
      ("above_zero", "0.0", "0.000002"),
      ("far_below_one_hundred", "60.0", "20.0"),
      ("below_one_hundred", "60.0", "39.999998"),
      ("above_one_hundred", "60.0", "40.000002"),
  )
  def test_percent_total_is_invalid_fails(self, first_count, second_count):
    element_string = f"""
      <Contest>
        <BallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <OtherType>total-percent</OtherType>
              <Count>{first_count}</Count>
            </VoteCounts>
            <VoteCounts>
              <OtherType>total-percent</OtherType>
              <Count>{second_count}</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </BallotSelection>
      </Contest>
    """
    element = etree.fromstring(element_string)

    with self.assertRaises(loggers.ElectionError):
      self.validator.check(element)

  def test_only_use_count_for_other_type_total_percent_regular_type_succeeds(
      self,
  ):
    element_string = """
      <Contest>
        <BallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total-percent</Type>
              <Count>60.0</Count>
            </VoteCounts>
            <VoteCounts>
              <Type>total-percent</Type>
              <Count>20.0</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </BallotSelection>
      </Contest>
    """
    element = etree.fromstring(element_string)

    self.validator.check(element)

  @parameterized.named_parameters(
      ("missing_count", "total-percent", ""),
      ("missing_other_type", "", "60.0"),
      ("count_not_a_number", "total-percent", "sixty"),
      ("other_type_not_total_percent", "percent-sum", "60.0"),
  )
  def test_vote_counts_without_numeric_total_percent_are_ignored_succeeds(
      self, vote_count_type, vote_count_value
  ):
    element_string = f"""
      <Contest>
        <BallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <OtherType>{vote_count_type}</OtherType>
              <Count>{vote_count_value}</Count>
            </VoteCounts>
            <VoteCounts>
              <OtherType>total-percent</OtherType>
              <Count>100.0</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </BallotSelection>
      </Contest>
    """
    element = etree.fromstring(element_string)

    self.validator.check(element)

  @parameterized.parameters(
      "AggregateBallotSelection",
      "BlankBallotSelection",
      "NoneOfTheAboveBallotSelection",
      "NullBallotSelection",
  )
  def test_special_ballot_selection_percent_counts_toward_total_succeeds(
      self, tag
  ):
    element_string = f"""
      <Contest>
        <BallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <OtherType>total-percent</OtherType>
              <Count>60.0</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </BallotSelection>
        <{tag}>
          <VoteCountsCollection>
            <VoteCounts>
              <OtherType>total-percent</OtherType>
              <Count>40.0</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{tag}>
      </Contest>
    """
    element = etree.fromstring(element_string)

    self.validator.check(element)

  def test_election_rules_include_percent_sum(self):
    self.assertIn(
        election_rules.PercentSum,
        election_rules.ELECTION_RULES,
    )


class PartisanPrimaryTest(absltest.TestCase):

  # elements test
  def test_elections_succeeds(self):
    election_string = """
      <ElectionReport>
        <Election/>
      </ElectionReport>
    """
    election_tree = etree.fromstring(election_string)
    validator = election_rules.PartisanPrimary(election_tree)

    self.assertEqual(validator.elements(), ["Election"])

  # check tests
  def test_party_ids_are_present_and_non_empty_succeeds(self):
    election_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>primary</Type>
          <Contest xsi:type="CandidateContest">
            <PrimaryPartyIds>abc123</PrimaryPartyIds>
          </Contest>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(election_string)
    election = root.find("Election")

    election_rules.PartisanPrimary(root).check(election)

  def test_party_ids_do_not_exist_no_party_partisan_primary_warns(
      self,
  ):
    election_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>partisan-primary-closed</Type>
          <Contest xsi:type="CandidateContest"/>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(election_string)
    election = root.find("Election")
    election.sourceline = 7

    with self.assertRaises(loggers.ElectionWarning):
      election_rules.PartisanPrimary(root).check(election)

  def test_party_ids_do_not_exist_empty_party_partisan_primary_warns(
      self,
  ):
    election_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>partisan-primary-closed</Type>
          <Contest xsi:type="CandidateContest">
            <PrimaryPartyIds></PrimaryPartyIds>
          </Contest>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(election_string)
    election = root.find("Election")
    election.sourceline = 7

    with self.assertRaises(loggers.ElectionWarning):
      election_rules.PartisanPrimary(root).check(election)

  def test_party_ids_do_not_exist_white_space_partisan_primary_warns(
      self,
  ):
    election_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>partisan-primary-closed</Type>
          <Contest xsi:type="CandidateContest">
            <PrimaryPartyIds>      </PrimaryPartyIds>
          </Contest>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(election_string)
    election = root.find("Election")
    election.sourceline = 7

    with self.assertRaises(loggers.ElectionWarning):
      election_rules.PartisanPrimary(root).check(election)

  def test_party_ids_do_not_exist_no_party_open_primary_election_warns(
      self,
  ):
    election_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>partisan-primary-open</Type>
          <Contest xsi:type="CandidateContest"/>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(election_string)
    election = root.find("Election")
    election.sourceline = 7

    with self.assertRaises(loggers.ElectionWarning):
      election_rules.PartisanPrimary(root).check(election)

  def test_missing_party_ids_general_election_succeeds(self):
    election_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>general</Type>
          <Contest xsi:type="CandidateContest"/>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(election_string)
    election = root.find("Election")
    election.sourceline = 7

    election_rules.PartisanPrimary(root).check(election)

  def test_missing_party_ids_nonpartisan_primary_succeeds(self):
    election_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>primary</Type>
          <Contest xsi:type="CandidateContest"/>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(election_string)
    election = root.find("Election")
    election.sourceline = 7

    election_rules.PartisanPrimary(root).check(election)

  def test_missing_party_ids_no_election_type_succeeds(self):
    election_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Contest xsi:type="CandidateContest"/>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(election_string)
    election = root.find("Election")
    election.sourceline = 7

    election_rules.PartisanPrimary(root).check(election)

  def test_handles_multiple_elections_succeeds(self):
    election_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>primary</Type>
          <Contest xsi:type="CandidateContest">
            <PrimaryPartyIds>abc123</PrimaryPartyIds>
            <Name>2020 Primary Election</Name>
          </Contest>
        </Election>
        <Election>
          <Type>general</Type>
          <Contest xsi:type="CandidateContest">
            <Name>2020 General Election</Name>
          </Contest>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(election_string)
    elections = root.findall("Election")
    for election in elections:
      election.sourceline = 7

      election_rules.PartisanPrimary(root).check(election)

  def test_partisan_primary_with_party_ids_succeeds(self):
    election_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>partisan-primary-closed</Type>
          <Contest xsi:type="CandidateContest">
            <PrimaryPartyIds>par-fake</PrimaryPartyIds>
          </Contest>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(election_string)
    election = root.find("Election")
    validator = election_rules.PartisanPrimary(root)

    validator.check(election)

  def test_missing_party_ids_message_contains_election_type_warns(self):
    election_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>partisan-primary-open</Type>
          <Contest xsi:type="CandidateContest"/>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(election_string)
    election = root.find("Election")
    validator = election_rules.PartisanPrimary(root)

    with self.assertRaises(loggers.ElectionWarning) as context:
      validator.check(election)
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Election is of ElectionType partisan-primary-open but PrimaryPartyIds"
        " is not present or is empty",
    )
    self.assertEqual(context.exception.log_entry[0].elements, [election])

  def test_tree_without_election_missing_party_ids_warns(self):
    election_tree = etree.fromstring("<ElectionReport/>")
    election_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>partisan-primary-open</Type>
          <Contest xsi:type="CandidateContest"/>
        </Election>
      </ElectionReport>
    """
    election = etree.fromstring(election_string).find("Election")
    validator = election_rules.PartisanPrimary(election_tree)

    with self.assertRaises(loggers.ElectionWarning):
      validator.check(election)

  def test_election_rules_include_partisan_primary(self):
    self.assertIn(
        election_rules.PartisanPrimary,
        election_rules.ELECTION_RULES,
    )


class PartisanPrimaryHeuristicTest(absltest.TestCase):

  def setUp(self):
    super().setUp()
    self.validator = election_rules.PartisanPrimaryHeuristic()

  def test_elections_succeeds(self):
    self.assertEqual(self.validator.elements(), ["Election"])

  def test_contests_that_do_not_suggest_primary_no_name_succeeds(self):
    root_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>general</Type>
          <Contest xsi:type="CandidateContest"/>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(root_string)
    election = root.find("Election")

    self.validator.check(election)

  def test_contests_that_do_not_suggest_primary_empty_name_succeeds(
      self,
  ):
    root_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>general</Type>
          <Contest xsi:type="CandidateContest">
            <Name></Name>
          </Contest>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(root_string)
    election = root.find("Election").find("Contest")

    self.validator.check(election)

  def test_possible_primary_detected_dem_warns(self):
    root_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>general</Type>
          <Contest xsi:type="CandidateContest">
            <Name>Might Be Primary (dem)</Name>
          </Contest>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(root_string)
    election = root.find("Election")
    election.find("Contest").sourceline = 7

    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(election)

  def test_possible_primary_detected_rep_warns(self):
    root_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>general</Type>
          <Contest xsi:type="CandidateContest">
            <Name>Might Be Primary (rep)</Name>
          </Contest>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(root_string)
    election = root.find("Election")
    election.find("Contest").sourceline = 7

    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(election)

  def test_possible_primary_detected_lib_warns(self):
    root_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>general</Type>
          <Contest xsi:type="CandidateContest">
            <Name>Might Be Primary (lib)</Name>
          </Contest>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(root_string)
    election = root.find("Election")
    election.find("Contest").sourceline = 7

    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(election)

  def test_primary_election_with_party_text_in_contest_name_succeeds(self):
    root_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>primary</Type>
          <Contest xsi:type="CandidateContest">
            <Name>Might Be Primary (dem)</Name>
          </Contest>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(root_string)
    election = root.find("Election")

    self.validator.check(election)

  def test_possible_primary_detected_message_contains_contest_name_warns(self):
    root_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <Type>general</Type>
          <Contest xsi:type="CandidateContest">
            <Name>Might Be Primary (rep)</Name>
          </Contest>
        </Election>
      </ElectionReport>
    """
    root = etree.fromstring(root_string)
    election = root.find("Election")
    contest = election.find("Contest")

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(election)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Name of contest - Might Be Primary (rep), contains text that implies"
        " it is a partisan primary but is not marked up as such.",
    )
    self.assertEqual(context.exception.log_entry[0].elements, [contest])

  def test_election_rules_include_partisan_primary_heuristic(self):
    self.assertIn(
        election_rules.PartisanPrimaryHeuristic,
        election_rules.ELECTION_RULES,
    )


class CandidatesReferencedInRelatedContestsTest(absltest.TestCase):

  def setUp(self):
    super(CandidatesReferencedInRelatedContestsTest, self).setUp()
    self.validator = election_rules.CandidatesReferencedInRelatedContests()

  # elements test
  def test_election_report_succeeds(self):
    self.assertEqual(self.validator.elements(), ["ElectionReport"])

  # _register_person_to_candidate_to_contests tests
  def test_map_of_persons_to_candidates_to_contests_succeeds(self):
    election_report = """
      <ElectionReport>
        <PersonCollection>
          <Person objectId="per001"/>
          <Person objectId="per002"/>
        </PersonCollection>
        <CandidateCollection>
          <Candidate objectId="can001">
            <PersonId>per001</PersonId>
          </Candidate>
          <Candidate objectId="can002">
            <PersonId>per002</PersonId>
          </Candidate>
          <Candidate objectId="can003">
            <PersonId>per002</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="con001">
            <CandidateIds>can001 can002</CandidateIds>
          </Contest>
          <Contest objectId="con002">
            <CandidateIds>can001 can003</CandidateIds>
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    report_elem = etree.fromstring(election_report)
    expected_mapping = {
        "per001": {
            "can001": ["con001", "con002"],
        },
        "per002": {
            "can002": ["con001"],
            "can003": ["con002"],
        },
    }

    actual_mapping = self.validator._register_person_to_candidate_to_contests(
        report_elem
    )

    self.assertEqual(actual_mapping, expected_mapping)

  def test_candidate_is_not_referenced_in_a_contest_fails(self):
    election_report = """
      <ElectionReport>
        <PersonCollection>
          <Person objectId="per001"/>
          <Person objectId="per002"/>
        </PersonCollection>
        <CandidateCollection>
          <Candidate objectId="can001">
            <PersonId>per001</PersonId>
          </Candidate>
          <Candidate objectId="can002">
            <PersonId>per002</PersonId>
          </Candidate>
          <Candidate objectId="can003">
            <PersonId>per002</PersonId>
          </Candidate>
          <Candidate objectId="can004">
            <PersonId>per001</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="con001">
            <CandidateIds>can001 can002</CandidateIds>
          </Contest>
          <Contest objectId="con002">
            <CandidateIds>can001 can003</CandidateIds>
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    report_elem = etree.fromstring(election_report)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator._register_person_to_candidate_to_contests(report_elem)
    self.assertEqual(
        context.exception.log_entry[0].message,
        (
            "A Candidate should be referenced in a Contest. "
            "Candidate can004 is not referenced."
        ),
    )

  # _construct_contest_graph tests
  def test_creates_node_for_each_contest_no_relationships_succeeds(self):
    election_report = """
      <ContestCollection>
        <Contest objectId="con001"/>
        <Contest objectId="con002"/>
        <Contest objectId="con003"/>
      </ContestCollection>
    """
    report_elem = etree.fromstring(election_report)
    expected_contest_nodes = ["con001", "con002", "con003"]

    self.validator._construct_contest_graph(report_elem)

    for node in expected_contest_nodes:
      found_node = node in self.validator.contest_graph.nodes()
      if not found_node:
        self.fail(
            f"No matching node found for id: {node.id} and relative set: "
            f"{node.relatives}"
        )

  def test_composing_contests_are_connected_succeeds(
      self,
  ):
    election_report = """
      <ContestCollection>
        <Contest objectId="con001">
          <ComposingContestIds>con002 con003</ComposingContestIds>
        </Contest>
        <Contest objectId="con002"/>
        <Contest objectId="con003"/>
        <Contest objectId="con004">
          <ComposingContestIds>con005 con006</ComposingContestIds>
        </Contest>
        <Contest objectId="con005"/>
        <Contest objectId="con006"/>
      </ContestCollection>
    """
    report_elem = etree.fromstring(election_report)

    self.validator._construct_contest_graph(report_elem)

    self.assertTrue(
        networkx.has_path(self.validator.contest_graph, "con001", "con002")
    )
    self.assertTrue(
        networkx.has_path(self.validator.contest_graph, "con002", "con003")
    )

  def test_invalid_composing_contest_id_fails(self):
    election_report = """
      <ContestCollection>
        <Contest objectId="con001">
          <ComposingContestIds>con004</ComposingContestIds>
        </Contest>
        <Contest objectId="con002"/>
        <Contest objectId="con003"/>
      </ContestCollection>
    """
    report_elem = etree.fromstring(election_report)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator._construct_contest_graph(report_elem)
    self.assertEqual(
        context.exception.log_entry[0].message,
        (
            "Contest con001 contains a composing Contest Id "
            "(con004) that does not exist."
        ),
    )

  def test_tree_roots_are_connected_for_any_subsequent_relationship_succeeds(
      self,
  ):
    election_report = """
      <ContestCollection>
        <Contest objectId="con001">
          <ComposingContestIds>con002 con003</ComposingContestIds>
        </Contest>
        <Contest objectId="con002">
          <SubsequentContestId>con005</SubsequentContestId>
        </Contest>
        <Contest objectId="con003"/>
        <Contest objectId="con004">
          <ComposingContestIds>con005 con006</ComposingContestIds>
        </Contest>
        <Contest objectId="con005"/>
        <Contest objectId="con006"/>
      </ContestCollection>
    """
    report_elem = etree.fromstring(election_report)

    self.validator._construct_contest_graph(report_elem)

    # assert roots are connected for subsequent relationships
    self.assertTrue(
        networkx.has_path(self.validator.contest_graph, "con002", "con005")
    )

  def test_invalid_subsequent_contest_id_fails(self):
    election_report = """
      <ContestCollection>
        <Contest objectId="con001">
          <SubsequentContestId>con004</SubsequentContestId>
        </Contest>
        <Contest objectId="con002"/>
        <Contest objectId="con003"/>
      </ContestCollection>
    """
    report_elem = etree.fromstring(election_report)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator._construct_contest_graph(report_elem)
    self.assertEqual(
        context.exception.log_entry[0].message,
        (
            "Contest con001 contains a subsequent Contest Id "
            "(con004) that does not exist."
        ),
    )

  def test_any_contest_in_given_list_not_related_parent_child_succeeds(
      self,
  ):
    election_report = """
      <ContestCollection>
        <Contest objectId="con001">
          <ComposingContestIds>con002</ComposingContestIds>
        </Contest>
        <Contest objectId="con002"/>
        <Contest objectId="con003"/>
      </ContestCollection>
    """
    report_elem = etree.fromstring(election_report)
    contest_id_list = ["con001", "con002", "con003"]

    self.validator._construct_contest_graph(report_elem)
    are_related = self.validator._check_candidate_contests_are_related(
        contest_id_list
    )

    self.assertFalse(are_related)

  def test_all_contests_in_given_list_are_related_composing_rel_succeeds(
      self,
  ):
    election_report = """
      <ContestCollection>
        <Contest objectId="con001">
          <ComposingContestIds>con003</ComposingContestIds>
        </Contest>
        <Contest objectId="con003">
          <ComposingContestIds>con004</ComposingContestIds>
        </Contest>
        <Contest objectId="con004"/>
      </ContestCollection>
    """
    report_elem = etree.fromstring(election_report)
    contest_id_list = ["con001", "con003", "con004"]

    self.validator._construct_contest_graph(report_elem)
    are_related = self.validator._check_candidate_contests_are_related(
        contest_id_list
    )

    self.assertTrue(are_related)

  def test_all_contests_in_given_list_are_related_subsequent_rel_succeeds(
      self,
  ):
    election_report = """
      <ContestCollection>
        <Contest objectId="con001">
          <SubsequentContestId>con003</SubsequentContestId>
        </Contest>
        <Contest objectId="con003">
          <SubsequentContestId>con004</SubsequentContestId>
        </Contest>
        <Contest objectId="con004"/>
      </ContestCollection>
    """
    report_elem = etree.fromstring(election_report)
    contest_id_list = ["con001", "con003", "con004"]

    self.validator._construct_contest_graph(report_elem)
    are_related = self.validator._check_candidate_contests_are_related(
        contest_id_list
    )

    self.assertTrue(are_related)

  def test_contest_trees_not_related_composing_rel_succeeds(
      self,
  ):
    election_report = """
      <ContestCollection>
        <Contest objectId="con001">
          <ComposingContestIds>con002</ComposingContestIds>
        </Contest>
        <Contest objectId="con002"/>
        <Contest objectId="con003">
          <ComposingContestIds>con004</ComposingContestIds>
        </Contest>
        <Contest objectId="con004"/>
      </ContestCollection>
    """
    report_elem = etree.fromstring(election_report)
    contest_id_list = ["con001", "con002", "con003", "con004"]

    self.validator._construct_contest_graph(report_elem)
    are_related = self.validator._check_candidate_contests_are_related(
        contest_id_list
    )

    self.assertFalse(are_related)

  # _check_separate_candidates_not_related tests
  def test_separate_candidates_belong_to_separate_contest_families_succeeds(
      self,
  ):
    election_report = """
      <ContestCollection>
        <Contest objectId="con001">
          <ComposingContestIds>con002</ComposingContestIds>
        </Contest>
        <Contest objectId="con002"/>
        <Contest objectId="con003">
          <ComposingContestIds>con004</ComposingContestIds>
        </Contest>
        <Contest objectId="con004"/>
        <Contest objectId="con005">
          <ComposingContestIds>con006</ComposingContestIds>
        </Contest>
        <Contest objectId="con006"/>
      </ContestCollection>
    """
    report_elem = etree.fromstring(election_report)
    # separate candidates for each contest family
    candidate_contest_mapping = {
        "can001": ["con001", "con002"],
        "can002": ["con003", "con004"],
        "can003": ["con005", "con006"],
    }

    self.validator._construct_contest_graph(report_elem)
    valid_cands = self.validator._check_separate_candidates_not_related(
        candidate_contest_mapping
    )

    self.assertTrue(valid_cands)

  def test_separate_candidates_belong_to_related_contest_families_succeeds(
      self,
  ):
    election_report = """
      <ContestCollection>
        <Contest objectId="con001">
          <ComposingContestIds>con002 con003</ComposingContestIds>
        </Contest>
        <Contest objectId="con002"/>
        <Contest objectId="con003">
          <ComposingContestIds>con004</ComposingContestIds>
        </Contest>
        <Contest objectId="con004"/>
        <Contest objectId="con005">
          <ComposingContestIds>con006</ComposingContestIds>
        </Contest>
        <Contest objectId="con006"/>
      </ContestCollection>
    """
    report_elem = etree.fromstring(election_report)
    # separate candidates for each contest family
    candidate_contest_mapping = {
        "can001": ["con001", "con002"],
        "can002": ["con003", "con004"],
        "can003": ["con005", "con006"],
    }

    self.validator._construct_contest_graph(report_elem)
    valid_cands = self.validator._check_separate_candidates_not_related(
        candidate_contest_mapping
    )

    self.assertFalse(valid_cands)

  # check tests
  def test_same_person_candidates_in_unrelated_contests_succeeds(self):
    election_report = """
      <ElectionReport>
        <PersonCollection>
          <Person objectId="per001"/>
          <Person objectId="per002"/>
        </PersonCollection>
        <CandidateCollection>
          <Candidate objectId="can001">
            <PersonId>per001</PersonId>
          </Candidate>
          <Candidate objectId="can002">
            <PersonId>per001</PersonId>
          </Candidate>
          <Candidate objectId="can003">
            <PersonId>per002</PersonId>
          </Candidate>
          <Candidate objectId="can004">
            <PersonId>per002</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="con001">
            <CandidateIds>can001 can003</CandidateIds>
          </Contest>
          <Contest objectId="con002">
            <CandidateIds>can002 can004</CandidateIds>
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    report_elem = etree.fromstring(election_report)

    self.validator.check(report_elem)

  def test_repeat_candidates_valid_in_related_contests_composing_succeeds(
      self,
  ):
    election_report = """
      <ElectionReport>
        <PersonCollection>
          <Person objectId="per001"/>
          <Person objectId="per002"/>
        </PersonCollection>
        <CandidateCollection>
          <Candidate objectId="can001">
            <PersonId>per001</PersonId>
          </Candidate>
          <Candidate objectId="can002">
            <PersonId>per002</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="con001">
            <CandidateIds>can001 can002</CandidateIds>
            <ComposingContestIds>con002</ComposingContestIds>
          </Contest>
          <Contest objectId="con002">
            <CandidateIds>can001 can002</CandidateIds>
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    report_elem = etree.fromstring(election_report)

    self.validator.check(report_elem)

  def test_repeat_candidate_valid_in_sibling_composing_contests_succeeds(
      self,
  ):
    election_report = """
      <ElectionReport>
        <PersonCollection>
          <Person objectId="per001"/>
        </PersonCollection>
        <CandidateCollection>
          <Candidate objectId="can001">
            <PersonId>per001</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="parent" type="CandidateContest">
            <ComposingContestIds>child1 child2</ComposingContestIds>
          </Contest>
          <Contest objectId="child1" type="CandidateContest">
            <BallotSelection objectId="one" type="CandidateSelection">
              <CandidateIds>can001</CandidateIds>
            </BallotSelection>
          </Contest>
          <Contest objectId="child2" type="CandidateContest">
            <BallotSelection objectId="two" type="CandidateSelection">
              <CandidateIds>can001</CandidateIds>
            </BallotSelection>
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    report_elem = etree.fromstring(election_report)

    self.validator.check(report_elem)

  def test_repeat_candidates_valid_composing_multi_depth_succeeds(self):
    election_report = """
      <ElectionReport>
        <PersonCollection>
          <Person objectId="per001"/>
          <Person objectId="per002"/>
          <Person objectId="per003"/>
        </PersonCollection>
        <CandidateCollection>
          <Candidate objectId="can001">
            <PersonId>per001</PersonId>
          </Candidate>
          <Candidate objectId="can002">
            <PersonId>per002</PersonId>
          </Candidate>
          <Candidate objectId="can003">
            <PersonId>per003</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="con001">
            <CandidateIds>can001 can002 can003</CandidateIds>
            <ComposingContestIds>con002</ComposingContestIds>
          </Contest>
          <Contest objectId="con002">
            <CandidateIds>can001 can002</CandidateIds>
            <ComposingContestIds>con003</ComposingContestIds>
          </Contest>
          <Contest objectId="con003">
            <CandidateIds>can001 can003</CandidateIds>
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    report_elem = etree.fromstring(election_report)

    self.validator.check(report_elem)

  def test_repeat_candidates_valid_in_related_contests_subsequent_succeeds(
      self,
  ):
    election_report = """
      <ElectionReport>
        <PersonCollection>
          <Person objectId="per001"/>
          <Person objectId="per002"/>
        </PersonCollection>
        <CandidateCollection>
          <Candidate objectId="can001">
            <PersonId>per001</PersonId>
          </Candidate>
          <Candidate objectId="can002">
            <PersonId>per002</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="con001">
            <CandidateIds>can001 can002</CandidateIds>
            <SubsequentContestId>con002</SubsequentContestId>
          </Contest>
          <Contest objectId="con002">
            <CandidateIds>can001 can002</CandidateIds>
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    report_elem = etree.fromstring(election_report)

    self.validator.check(report_elem)

  def test_repeat_candidate_valid_in_related_contests_subsequent_of_subsequent_succeeds(
      self,
  ):
    election_report = """
      <ElectionReport>
        <PersonCollection>
          <Person objectId="per001"/>
        </PersonCollection>
        <CandidateCollection>
          <Candidate objectId="can001">
            <PersonId>per001</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="rep" type="CandidateContest">
            <BallotSelection objectId="two" type="CandidateSelection">
              <CandidateIds>can001</CandidateIds>
            </BallotSelection>
            <SubsequentContestId>gen</SubsequentContestId>
          </Contest>
          <Contest objectId="dem" type="CandidateContest">
            <BallotSelection objectId="one" type="CandidateSelection">
              <CandidateIds>can001</CandidateIds>
            </BallotSelection>
            <SubsequentContestId>runoff</SubsequentContestId>
          </Contest>
          <Contest objectId="runoff" type="CandidateContest">
            <SubsequentContestId>gen</SubsequentContestId>
          </Contest>
          <Contest objectId="gen" type="CandidateContest">
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    report_elem = etree.fromstring(election_report)

    self.validator.check(report_elem)

  def test_repeat_candidate_valid_in_related_contests_subsequent_of_composing_succeeds(
      self,
  ):
    election_report = """
      <ElectionReport>
        <PersonCollection>
          <Person objectId="per001"/>
          <Person objectId="per002"/>
        </PersonCollection>
        <CandidateCollection>
          <Candidate objectId="can001">
            <PersonId>per001</PersonId>
          </Candidate>
          <Candidate objectId="can002">
            <PersonId>per002</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="gen" type="CandidateContest">
            <ComposingContestIds>rep dem</ComposingContestIds>
            <SubsequentContestId>runoff</SubsequentContestId>
          </Contest>
          <Contest objectId="rep" type="CandidateContest">
            <BallotSelection objectId="one" type="CandidateSelection">
              <CandidateIds>can001</CandidateIds>
            </BallotSelection>
          </Contest>
          <Contest objectId="dem" type="CandidateContest">
            <BallotSelection objectId="two" type="CandidateSelection">
              <CandidateIds>can002</CandidateIds>
            </BallotSelection>
          </Contest>
          <Contest objectId="runoff" type="CandidateContest">
            <BallotSelection objectId="two_runoff" type="CandidateSelection">
              <CandidateIds>can002</CandidateIds>
            </BallotSelection>
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    report_elem = etree.fromstring(election_report)

    self.validator.check(report_elem)

  def test_repeat_candidates_valid_repeat_subsequent_succeeds(self):
    election_report = """
      <ElectionReport>
        <PersonCollection>
          <Person objectId="per001"/>
          <Person objectId="per002"/>
          <Person objectId="per003"/>
          <Person objectId="per004"/>
        </PersonCollection>
        <CandidateCollection>
          <Candidate objectId="can001">
            <PersonId>per001</PersonId>
          </Candidate>
          <Candidate objectId="can002">
            <PersonId>per002</PersonId>
          </Candidate>
          <Candidate objectId="can003">
            <PersonId>per003</PersonId>
          </Candidate>
          <Candidate objectId="can004">
            <PersonId>per004</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="con001">
            <Name>New York Democratic Primary</Name>
            <CandidateIds>can001 can002 can004</CandidateIds>
            <SubsequentContestId>con003</SubsequentContestId>
          </Contest>
          <Contest objectId="con002">
            <Name>New York Republican Primary</Name>
            <CandidateIds>can003 can004</CandidateIds>
            <SubsequentContestId>con003</SubsequentContestId>
          </Contest>
          <Contest objectId="con003">
            <Name>General Election</Name>
            <CandidateIds>can001 can003</CandidateIds>
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    # The winner of each primary go on to the general election
    # the general election contest is the subsequent contest for both primaries
    report_elem = etree.fromstring(election_report)

    self.validator.check(report_elem)

  def test_repeat_candidates_valid_subsequent_multi_depth_succeeds(self):
    election_report = """
      <ElectionReport>
        <PersonCollection>
          <Person objectId="per001"/>
          <Person objectId="per002"/>
          <Person objectId="per003"/>
          <Person objectId="per004"/>
        </PersonCollection>
        <CandidateCollection>
          <Candidate objectId="can001">
            <PersonId>per001</PersonId>
          </Candidate>
          <Candidate objectId="can002">
            <PersonId>per002</PersonId>
          </Candidate>
          <Candidate objectId="can003">
            <PersonId>per003</PersonId>
          </Candidate>
          <Candidate objectId="can004">
            <PersonId>per004</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="con001">
            <Name>New York Democratic Primary</Name>
            <CandidateIds>can001 can002</CandidateIds>
            <SubsequentContestId>con003</SubsequentContestId>
          </Contest>
          <Contest objectId="con002">
            <Name>New York Republican Primary</Name>
            <CandidateIds>can003 can004</CandidateIds>
            <SubsequentContestId>con003</SubsequentContestId>
          </Contest>
          <Contest objectId="con003">
            <Name>General Election</Name>
            <CandidateIds>can001 can003</CandidateIds>
            <SubsequentContestId>con004</SubsequentContestId>
          </Contest>
          <Contest objectId="con004">
            <Name>General Runoff Election</Name>
            <CandidateIds>can001 can003</CandidateIds>
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    # The winner of each primary go on to the general election
    # The general election contest is the subsequent contest for both primaries
    # The general election leads into the runoff as its subsequent contest
    report_elem = etree.fromstring(election_report)

    self.validator.check(report_elem)

  def test_same_candidate_in_unrelated_contests_fails(self):
    election_report = """
      <ElectionReport>
        <PersonCollection>
          <Person objectId="per001"/>
          <Person objectId="per002"/>
        </PersonCollection>
        <CandidateCollection>
          <Candidate objectId="can001">
            <PersonId>per001</PersonId>
          </Candidate>
          <Candidate objectId="can003">
            <PersonId>per002</PersonId>
          </Candidate>
          <Candidate objectId="can004">
            <PersonId>per002</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="con001">
            <CandidateIds>can001 can003</CandidateIds>
          </Contest>
          <Contest objectId="con002">
            <CandidateIds>can001 can004</CandidateIds>
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    report_elem = etree.fromstring(election_report)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(report_elem)
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        (
            "Candidate can001 appears in the following contests"
            " which are not all related: con001, con002"
        ),
    )

  def test_person_has_multiple_candidates_in_related_contests_fails(
      self,
  ):
    election_report = """
      <ElectionReport>
        <PersonCollection>
          <Person objectId="per001"/>
          <Person objectId="per002"/>
        </PersonCollection>
        <CandidateCollection>
          <Candidate objectId="can001">
            <PersonId>per001</PersonId>
          </Candidate>
          <Candidate objectId="can002">
            <PersonId>per001</PersonId>
          </Candidate>
          <Candidate objectId="can003">
            <PersonId>per002</PersonId>
          </Candidate>
          <Candidate objectId="can004">
            <PersonId>per002</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="con001">
            <CandidateIds>can001 can003</CandidateIds>
            <ComposingContestIds>con002</ComposingContestIds>
          </Contest>
          <Contest objectId="con002">
            <CandidateIds>can002 can004</CandidateIds>
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    report_elem = etree.fromstring(election_report)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(report_elem)
    self.assertLen(context.exception.log_entry, 2)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Person per001 has separate candidates in contests that are related.",
    )
    self.assertEqual(
        context.exception.log_entry[1].message,
        "Person per002 has separate candidates in contests that are related.",
    )

  def test_person_has_multiple_candidates_in_subsequent_contests_fails(self):
    election_report = """
      <ElectionReport>
        <PersonCollection>
          <Person objectId="per001"/>
          <Person objectId="per002"/>
        </PersonCollection>
        <CandidateCollection>
          <Candidate objectId="can001">
            <PersonId>per001</PersonId>
          </Candidate>
          <Candidate objectId="can002">
            <PersonId>per001</PersonId>
          </Candidate>
          <Candidate objectId="can003">
            <PersonId>per002</PersonId>
          </Candidate>
          <Candidate objectId="can004">
            <PersonId>per002</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="con001">
            <CandidateIds>can001 can003</CandidateIds>
            <SubsequentContestId>con002</SubsequentContestId>
          </Contest>
          <Contest objectId="con002">
            <CandidateIds>can002 can004</CandidateIds>
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    report_elem = etree.fromstring(election_report)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(report_elem)
    self.assertLen(context.exception.log_entry, 2)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Person per001 has separate candidates in contests that are related.",
    )
    self.assertEqual(
        context.exception.log_entry[1].message,
        "Person per002 has separate candidates in contests that are related.",
    )

  def test_map_ignores_empty_candidate_ids_succeeds(self):
    election_report = """
      <ElectionReport>
        <CandidateCollection>
          <Candidate objectId="can-fake">
            <PersonId>per-fake</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="con-fake-1">
            <CandidateIds></CandidateIds>
          </Contest>
          <Contest objectId="con-fake-2">
            <CandidateIds>can-fake</CandidateIds>
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    report_element = etree.fromstring(election_report)

    actual_mapping = self.validator._register_person_to_candidate_to_contests(
        report_element
    )

    self.assertEqual(actual_mapping, {"per-fake": {"can-fake": ["con-fake-2"]}})

  def test_map_ignores_unreferenced_candidate_without_person_id_succeeds(
      self,
  ):
    election_report = """
      <ElectionReport>
        <CandidateCollection>
          <Candidate objectId="can-fake-1">
            <PersonId>per-fake</PersonId>
          </Candidate>
          <Candidate objectId="can-fake-2">
            <PersonId></PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="con-fake">
            <CandidateIds>can-fake-1</CandidateIds>
          </Contest>
        </ContestCollection>
      </ElectionReport>
    """
    report_element = etree.fromstring(election_report)

    actual_mapping = self.validator._register_person_to_candidate_to_contests(
        report_element
    )

    self.assertEqual(actual_mapping, {"per-fake": {"can-fake-1": ["con-fake"]}})

  def test_election_rules_include_candidates_in_related_contests(self):
    self.assertIn(
        election_rules.CandidatesReferencedInRelatedContests,
        election_rules.ELECTION_RULES,
    )


class ProperBallotSelectionTest(absltest.TestCase):

  def setUp(self):
    super(ProperBallotSelectionTest, self).setUp()
    self.validator = election_rules.ProperBallotSelection()

  def test_all_elements_listed_as_keys_in_selection_mapping_succeeds(
      self,
  ):
    self.assertEqual(
        list(self.validator.elements()),
        [
            "BallotMeasureContest",
            "CandidateContest",
            "PartyContest",
            "RetentionContest",
        ],
    )

  def test_all_selections_in_contest_are_of_matching_type_succeeds(self):
    contest_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Contest objectId="cc20002" xsi:type="CandidateContest">
          <BallotSelection objectId="cs111" xsi:type="CandidateSelection"/>
          <BallotSelection objectId="cs222" xsi:type="CandidateSelection"/>
          <BallotSelection objectId="cs333" xsi:type="CandidateSelection"/>
        </Contest>
      </ElectionReport>
    """
    element = etree.fromstring(contest_string)

    self.validator.check(element.find("Contest"))

  def test_all_selections_in_contest_are_not_of_matching_type_fails(
      self,
  ):
    contest_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Contest objectId="cc20002" xsi:type="CandidateContest">
          <BallotSelection objectId="cs111" xsi:type="CandidateSelection"/>
          <BallotSelection objectId="cs222" xsi:type="PartySelection"/>
          <BallotSelection objectId="cs333" xsi:type="CandidateSelection"/>
        </Contest>
      </ElectionReport>
    """
    element = etree.fromstring(contest_string)

    with self.assertRaises(loggers.ElectionError):
      self.validator.check(element.find("Contest"))

  def test_election_rules_include_proper_ballot_selection(self):
    self.assertIn(
        election_rules.ProperBallotSelection,
        election_rules.ELECTION_RULES,
    )


class CorrectCandidateSelectionCountTest(absltest.TestCase):

  def setUp(self):
    super(CorrectCandidateSelectionCountTest, self).setUp()
    self.validator = election_rules.CorrectCandidateSelectionCount()

  def test_elements_returns_candidate_selection(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["CandidateSelection"])

  def test_candidate_selection_with_missing_candidate_ids_warns(self):
    contest_string = """
      <Contest objectId="con-1" type="CandidateContest">
        <BallotSelection objectId="bs-1" type="CandidateSelection"/>
      </Contest>
    """
    element = etree.fromstring(contest_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(element.find("BallotSelection"))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "The CandidateSelection bs-1 does not reference any candidates.",
    )

  def test_candidate_selection_with_multiple_candidate_ids_warns(self):
    contest_string = """
      <Contest objectId="con-1" type="CandidateContest">
        <BallotSelection objectId="bs-1" type="CandidateSelection">
          <CandidateIds>cand-1</CandidateIds>
          <CandidateIds>cand-2</CandidateIds>
        </BallotSelection>
      </Contest>
    """
    element = etree.fromstring(contest_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(element.find("BallotSelection"))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "The CandidateSelection bs-1 is expected to have one CandidateIds but 2"
        " were found.",
    )

  def test_candidate_selection_with_single_candidate_ids_and_multiple_candidates_warns(
      self,
  ):
    contest_string = """
      <Contest objectId="con-1" type="CandidateContest">
        <BallotSelection objectId="bs-1" type="CandidateSelection">
          <CandidateIds>cand-1 cand-2 cand-3</CandidateIds>
        </BallotSelection>
      </Contest>
    """
    element = etree.fromstring(contest_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(element.find("BallotSelection"))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "CandidateIds for CandidateSelection bs-1 is expected to reference one"
        " candidate but 3 candidates were found. This warning can be ignored"
        " for party list elections.",
    )

  def test_candidate_selection_with_correct_candidate_ids_succeeds(self):
    contest_string = """
      <Contest objectId="con-1" type="CandidateContest">
        <BallotSelection objectId="bs-1" type="CandidateSelection">
          <CandidateIds>cand-1</CandidateIds>
        </BallotSelection>
      </Contest>
    """
    element = etree.fromstring(contest_string)

    self.validator.check(element.find("BallotSelection"))

  def test_election_rules_include_correct_candidate_selection_count(self):
    self.assertIn(
        election_rules.CorrectCandidateSelectionCount,
        election_rules.ELECTION_RULES,
    )


class SingularPartySelectionTest(absltest.TestCase):

  def setUp(self):
    super(SingularPartySelectionTest, self).setUp()
    self.validator = election_rules.SingularPartySelection()

  def test_elements_returns_party_selection(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["PartySelection"])

  def test_one_party_valid_succeeds(self):
    element_string = """
        <PartySelection objectId="ps-123">
          <PartyIds>par123</PartyIds>
        </PartySelection>
    """
    element = etree.fromstring(element_string)

    self.validator.check(element)

  def test_multiple_parties_fails(self):
    element_string = """
        <PartySelection objectId="ps-456-789">
          <PartyIds>par456 par789</PartyIds>
        </PartySelection>
    """
    element = etree.fromstring(element_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(element)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "PartySelection has more than one associated party.",
    )
    self.assertEqual(
        context.exception.log_entry[0].elements[0].get("objectId"),
        "ps-456-789",
    )

  def test_no_parties_fails(self):
    # Internal string is missing
    element_string = """
        <PartySelection objectId="ps-none">
          <PartyIds />
        </PartySelection>
    """
    element = etree.fromstring(element_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(element)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "PartySelection has no associated parties.",
    )
    self.assertEqual(
        context.exception.log_entry[0].elements[0].get("objectId"),
        "ps-none",
    )
    # Internal string is just blank space
    element_string = """
        <PartySelection objectId="ps-blank">
          <PartyIds> </PartyIds>
        </PartySelection>
    """
    element = etree.fromstring(element_string)
    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(element)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "PartySelection has no associated parties.",
    )
    self.assertEqual(
        context.exception.log_entry[0].elements[0].get("objectId"), "ps-blank"
    )

  def test_election_rules_include_singular_party_selection(self):
    self.assertIn(
        election_rules.SingularPartySelection,
        election_rules.ELECTION_RULES,
    )


class ValidateDuplicateColorsTest(absltest.TestCase):

  def setUp(self):
    super().setUp()
    self.validator = election_rules.ValidateDuplicateColors()

  def test_elements_returns_tree(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["tree"])

  def test_contest_with_party_with_no_color_warns(self):
    test_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest xsi:type="PartyContest">
              <BallotSelection>
                <PartyIds>par0003</PartyIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
        </Election>
        <PartyCollection>
          <Party objectId="par0003"/>
        </PartyCollection>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(test_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check()
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Party (par0003) in PartyContest should have either Color or"
        " Colors.DarkThemeColor and Colors.LightThemeColor set.",
    )

  def test_contest_with_party_with_dark_theme_color_but_no_light_theme_color_warns(
      self,
  ):
    test_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest xsi:type="PartyContest">
              <BallotSelection>
                <PartyIds>par0003</PartyIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
        </Election>
        <PartyCollection>
          <Party objectId="par0003">
            <Colors>
              <DarkThemeColor>000000</DarkThemeColor>
            </Colors>
          </Party>
        </PartyCollection>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(test_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check()
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Party (par0003) in PartyContest should have either Color or"
        " Colors.DarkThemeColor and Colors.LightThemeColor set.",
    )

  def test_contest_with_party_with_light_theme_color_but_no_dark_theme_color_warns(
      self,
  ):
    test_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest xsi:type="PartyContest">
              <BallotSelection>
                <PartyIds>par0003</PartyIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
        </Election>
        <PartyCollection>
          <Party objectId="par0003">
            <Colors>
              <LightThemeColor>000000</LightThemeColor>
            </Colors>
          </Party>
        </PartyCollection>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(test_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check()
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Party (par0003) in PartyContest should have either Color or"
        " Colors.DarkThemeColor and Colors.LightThemeColor set.",
    )

  def test_contest_with_parties_with_duplicate_colors_warns(self):
    test_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest xsi:type="PartyContest">
              <BallotSelection>
                <PartyIds>par0001</PartyIds>
              </BallotSelection>
              <BallotSelection>
                <PartyIds>par0002</PartyIds>
              </BallotSelection>
            </Contest>
            <Contest xsi:type="PartyContest">
              <BallotSelection>
                <PartyIds>par0003</PartyIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
        </Election>
        <PartyCollection>
          <Party objectId="par0001">
            <Color>ff0000</Color>
          </Party>
          <Party objectId="par0002">
            <Color>ff0000</Color>
          </Party>
          <Party objectId="par0003">
            <Color>ff0000</Color>
          </Party>
        </PartyCollection>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(test_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check()
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Parties have the same Color ff0000.",
    )
    self.assertLen(context.exception.log_entry[0].elements, 2)
    duplicated_parties = [
        context.exception.log_entry[0].elements[0].get("objectId"),
        context.exception.log_entry[0].elements[1].get("objectId"),
    ]
    self.assertEqual(duplicated_parties, ["par0001", "par0002"])

  def test_contest_with_parties_with_unique_colors_succeeds(self):
    test_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest xsi:type="PartyContest">
              <BallotSelection>
                <PartyIds>par0001</PartyIds>
              </BallotSelection>
              <BallotSelection>
                <PartyIds>par0002</PartyIds>
              </BallotSelection>
            </Contest>
            <Contest xsi:type="PartyContest">
              <BallotSelection>
                <PartyIds>par0003</PartyIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
        </Election>
        <PartyCollection>
          <Party objectId="par0001">
            <Color>ff0000</Color>
          </Party>
          <Party objectId="par0002">
            <Color>0000ff</Color>
          </Party>
          <Party objectId="par0003">
            <Color>ff0000</Color>
          </Party>
        </PartyCollection>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(test_string)

    self.validator.check()

  def test_contest_with_parties_with_duplicate_dark_theme_colors_warns(self):
    test_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest xsi:type="PartyContest">
              <BallotSelection>
                <PartyIds>par0001</PartyIds>
              </BallotSelection>
              <BallotSelection>
                <PartyIds>par0002</PartyIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
        </Election>
        <PartyCollection>
          <Party objectId="par0001">
            <Colors>
              <DarkThemeColor>ff0000</DarkThemeColor>
              <LightThemeColor>0000ff</LightThemeColor>
            </Colors>
          </Party>
          <Party objectId="par0002">
            <Colors>
              <DarkThemeColor>FF0000</DarkThemeColor>
              <LightThemeColor>00ff00</LightThemeColor>
            </Colors>
          </Party>
        </PartyCollection>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(test_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check()
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Parties have the same DarkThemeColor ff0000.",
    )
    self.assertLen(context.exception.log_entry[0].elements, 2)
    duplicated_parties = [
        context.exception.log_entry[0].elements[0].get("objectId"),
        context.exception.log_entry[0].elements[1].get("objectId"),
    ]
    self.assertEqual(duplicated_parties, ["par0001", "par0002"])

  def test_contest_with_parties_with_duplicate_light_theme_colors_warns(self):
    test_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest xsi:type="PartyContest">
              <BallotSelection>
                <PartyIds>par0001</PartyIds>
              </BallotSelection>
              <BallotSelection>
                <PartyIds>par0002</PartyIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
        </Election>
        <PartyCollection>
          <Party objectId="par0001">
            <Colors>
              <DarkThemeColor>0000ff</DarkThemeColor>
              <LightThemeColor>ff0000</LightThemeColor>
            </Colors>
          </Party>
          <Party objectId="par0002">
            <Colors>
              <DarkThemeColor>00ff00</DarkThemeColor>
              <LightThemeColor>FF0000</LightThemeColor>
            </Colors>
          </Party>
        </PartyCollection>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(test_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check()
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Parties have the same LightThemeColor ff0000.",
    )
    self.assertLen(context.exception.log_entry[0].elements, 2)
    duplicated_parties = [
        context.exception.log_entry[0].elements[0].get("objectId"),
        context.exception.log_entry[0].elements[1].get("objectId"),
    ]
    self.assertEqual(duplicated_parties, ["par0001", "par0002"])

  def test_contest_with_parties_with_unique_dark_and_light_theme_colors_succeeds(
      self,
  ):
    test_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest xsi:type="PartyContest">
              <BallotSelection>
                <PartyIds>par0001</PartyIds>
              </BallotSelection>
              <BallotSelection>
                <PartyIds>par0002</PartyIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
        </Election>
        <PartyCollection>
          <Party objectId="par0001">
            <Colors>
              <DarkThemeColor>000000</DarkThemeColor>
              <LightThemeColor>111111</LightThemeColor>
            </Colors>
          </Party>
          <Party objectId="par0002">
            <Colors>
              <DarkThemeColor>222222</DarkThemeColor>
              <LightThemeColor>333333</LightThemeColor>
            </Colors>
          </Party>
        </PartyCollection>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(test_string)

    self.validator.check()

  def test_contest_referencing_unknown_party_succeeds(self):
    test_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest objectId="con-fake" xsi:type="PartyContest">
              <BallotSelection objectId="ps-fake-1" xsi:type="PartySelection">
                <PartyIds>par-fake-unknown</PartyIds>
              </BallotSelection>
              <BallotSelection objectId="ps-fake-2" xsi:type="PartySelection">
                <PartyIds>par-fake</PartyIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
        </Election>
        <PartyCollection>
          <Party objectId="par-fake">
            <Color>ff0000</Color>
          </Party>
        </PartyCollection>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(test_string)

    self.validator.check()

  def test_election_rules_include_validate_duplicate_colors(self):
    self.assertIn(
        election_rules.ValidateDuplicateColors,
        election_rules.ELECTION_RULES,
    )


class MultipleCandidatesPointToTheSamePersonInTheSameContestTest(
    absltest.TestCase
):

  def setUp(self):
    super().setUp()
    self.validator = (
        election_rules.MultipleCandidatesPointToTheSamePersonInTheSameContest()
    )

  def test_elements_returns_tree(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["tree"])

  def test_valid_multiple_candidates_not_point_to_the_same_person_in_same_contest_succeeds(
      self,
  ):
    test_string = """
      <Election>
        <CandidateCollection>
          <Candidate objectId="can1">
            <PersonId>per1</PersonId>
          </Candidate>
          <Candidate objectId="can2">
            <PersonId>per2</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest>
            <BallotSelection>
              <CandidateIds>can1</CandidateIds>
            </BallotSelection>
            <BallotSelection>
              <CandidateIds>can2</CandidateIds>
            </BallotSelection>
          </Contest>
        </ContestCollection>
      </Election>
    """
    self.validator.election_tree = etree.fromstring(test_string)

    self.validator.check()

  def test_invalid_multiple_candidates_point_to_the_same_person_in_same_contest_fails(
      self,
  ):
    test_string = """
      <Election>
        <CandidateCollection>
          <Candidate objectId="can3">
            <PersonId>per3</PersonId>
          </Candidate>
          <Candidate objectId="can4">
            <PersonId>per3</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="contest2">
            <BallotSelection>
              <CandidateIds>can3</CandidateIds>
            </BallotSelection>
            <BallotSelection>
              <CandidateIds>can4</CandidateIds>
            </BallotSelection>
          </Contest>
        </ContestCollection>
      </Election>
    """
    self.validator.election_tree = etree.fromstring(test_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check()
    self.assertIn(
        (
            "Multiple candidates in Contest contest2 reference the same Person"
            " per3. Candidates: ['can3', 'can4']"
        ),
        context.exception.log_entry[0].message,
    )

  def test_valid_multiple_candidates_different_person_in_different_contest_succeeds(
      self,
  ):
    test_string = """
      <Election>
        <CandidateCollection>
          <Candidate objectId="can1">
            <PersonId>per1</PersonId>
          </Candidate>
          <Candidate objectId="can4">
            <PersonId>per1</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest>
            <BallotSelection>
              <CandidateIds>can1</CandidateIds>
            </BallotSelection>
          </Contest>
          <Contest>
            <BallotSelection>
              <CandidateIds>can4</CandidateIds>
            </BallotSelection>
          </Contest>
        </ContestCollection>
      </Election>
    """
    self.validator.election_tree = etree.fromstring(test_string)

    self.validator.check()

  def test_invalid_multiple_candidates_point_to_the_same_person_in_same_contest_with_two_contests_fails(
      self,
  ):
    test_string = """
      <Election>
        <CandidateCollection>
          <Candidate objectId="can1">
            <PersonId>per1</PersonId>
          </Candidate>
          <Candidate objectId="can3">
            <PersonId>per1</PersonId>
          </Candidate>
          <Candidate objectId="can4">
            <PersonId>per1</PersonId>
          </Candidate>
        </CandidateCollection>
        <ContestCollection>
          <Contest objectId="contest1">
            <BallotSelection>
              <CandidateIds>can1</CandidateIds>
            </BallotSelection>
            <BallotSelection>
              <CandidateIds>can3</CandidateIds>
            </BallotSelection>
          </Contest>
          <Contest objectId="contest2">
            <BallotSelection>
              <CandidateIds>can3</CandidateIds>
            </BallotSelection>
            <BallotSelection>
              <CandidateIds>can4</CandidateIds>
            </BallotSelection>
          </Contest>
        </ContestCollection>
      </Election>
    """
    self.validator.election_tree = etree.fromstring(test_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check()
    self.assertIn(
        (
            "Multiple candidates in Contest contest1 reference the same Person"
            " per1. Candidates: ['can1', 'can3']"
        ),
        context.exception.log_entry[0].message,
    )
    self.assertIn(
        (
            "Multiple candidates in Contest contest2 reference the same Person"
            " per1. Candidates: ['can3', 'can4']"
        ),
        context.exception.log_entry[1].message,
    )

  def test_election_rules_include_multiple_candidates_same_person(self):
    self.assertIn(
        election_rules.MultipleCandidatesPointToTheSamePersonInTheSameContest,
        election_rules.ELECTION_RULES,
    )


class SelfDeclaredCandidateMethodTest(absltest.TestCase):

  def setUp(self):
    super(SelfDeclaredCandidateMethodTest, self).setUp()
    self.validator = election_rules.SelfDeclaredCandidateMethod()

  def test_elements_returns_candidate(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["Candidate"])

  def test_valid_candidate_method_succeeds(self):
    self_declared_method = """
        <Candidate objectId="can-1001-kenyatta">
          <BallotName>
            <Text language="en">Uhuru Kenyatta</Text>
            <Text language="sw">Uhuru Kenyatta</Text>
          </BallotName>
          <ExternalIdentifiers>
            <ExternalIdentifier>
              <Type>other</Type>
              <OtherType>stable</OtherType>
              <Value>can-per-100</Value>
            </ExternalIdentifier>
          </ExternalIdentifiers>
          <IsIncumbent>1</IsIncumbent>
          <IsTopTicket>1</IsTopTicket>
          <PartyId>par-jubilee</PartyId>
          <PersonId>per-001-kenyatta</PersonId>
          <PostElectionStatus>projected-winner</PostElectionStatus>
          <PreElectionStatus>self-declared</PreElectionStatus>
        </Candidate>
    """

    self.validator.check(etree.fromstring(self_declared_method))

  def test_valid_qualified_check_method_succeeds(self):
    self_declared_method = """
        <Candidate objectId="can-1001-kenyatta">
          <BallotName>
            <Text language="en">Uhuru Kenyatta</Text>
            <Text language="sw">Uhuru Kenyatta</Text>
          </BallotName>
          <ExternalIdentifiers>
            <ExternalIdentifier>
              <Type>other</Type>
              <OtherType>electoral-commission</OtherType>
              <Value>can-per-100</Value>
            </ExternalIdentifier>
          </ExternalIdentifiers>
          <IsIncumbent>1</IsIncumbent>
          <IsTopTicket>1</IsTopTicket>
          <PartyId>par-jubilee</PartyId>
          <PersonId>per-001-kenyatta</PersonId>
          <PostElectionStatus>projected-winner</PostElectionStatus>
          <PreElectionStatus>qualified</PreElectionStatus>
        </Candidate>
    """

    self.validator.check(etree.fromstring(self_declared_method))

  def test_invalid_candidate_method_warns(self):
    self_declared_method = """
        <Candidate objectId="can-1001-kenyatta">
          <BallotName>
            <Text language="en">Uhuru Kenyatta</Text>
            <Text language="sw">Uhuru Kenyatta</Text>
          </BallotName>
          <ExternalIdentifiers>
            <ExternalIdentifier>
              <Type>other</Type>
              <OtherType>stable</OtherType>
              <Value>can-per-100</Value>
            </ExternalIdentifier>
            <ExternalIdentifier>
              <Type>other</Type>
              <OtherType>electoral-commission</OtherType>
              <Value>H2NY22097</Value>
            </ExternalIdentifier>
          </ExternalIdentifiers>
          <IsIncumbent>1</IsIncumbent>
          <IsTopTicket>1</IsTopTicket>
          <PartyId>par-jubilee</PartyId>
          <PersonId>per-001-kenyatta</PersonId>
          <PostElectionStatus>projected-winner</PostElectionStatus>
          <PreElectionStatus>self-declared</PreElectionStatus>
        </Candidate>
    """

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(etree.fromstring(self_declared_method))
    self.assertIn(
        "A self declared candidate cannot have an electoral-commission id."
        " Please update the candidate Pre election Status.",
        context.exception.log_entry[0].message,
    )

  def test_election_rules_include_self_declared_candidate_method(self):
    self.assertIn(
        election_rules.SelfDeclaredCandidateMethod,
        election_rules.ELECTION_RULES,
    )


class DuplicateContestNamesTest(absltest.TestCase):

  def setUp(self):
    super(DuplicateContestNamesTest, self).setUp()
    self.validator = election_rules.DuplicateContestNames()

  def test_elements_returns_contest_collection(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["ContestCollection"])

  def test_every_contest_has_a_unique_name_succeeds(self):
    root_string = """
      <ContestCollection>
        <Contest>
          <Name>President</Name>
        </Contest>
        <Contest>
          <Name>Secretary</Name>
        </Contest>
      </ContestCollection>
    """
    election_tree = etree.fromstring(root_string)

    self.validator.check(election_tree)

  def test_contest_is_missing_name_or_name_is_empty_missing_fails(
      self,
  ):
    root_string = """
      <ContestCollection>
        <Contest/>
      </ContestCollection>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError):
      self.validator.check(election_tree)

  def test_contest_is_missing_name_or_name_is_empty_empty_fails(
      self,
  ):
    root_string = """
      <ContestCollection>
        <Contest>
          <Name></Name>
        </Contest>
      </ContestCollection>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError):
      self.validator.check(election_tree)

  def test_name_is_not_unique_fails(self):
    root_string = """
      <ContestCollection>
        <Contest>
          <Name>President</Name>
        </Contest>
        <Contest>
          <Name>President</Name>
        </Contest>
      </ContestCollection>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError):
      self.validator.check(election_tree)

  def test_election_rules_include_duplicate_contest_names(self):
    self.assertIn(
        election_rules.DuplicateContestNames,
        election_rules.ELECTION_RULES,
    )


class DuplicateBallotTitleSeatPairTest(absltest.TestCase):

  def setUp(self):
    super(DuplicateBallotTitleSeatPairTest, self).setUp()
    self.validator = election_rules.DuplicateBallotTitleSeatPair()

  def test_elements_returns_contest_collection(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["ContestCollection"])

  def testEveryBallotTitleSeatPairIsUniqueBySeat(self):
    root_string = """
      <ContestCollection>
        <Contest>
          <BallotTitle>
            <Text language="en">Ballot Title same</Text>
          </BallotTitle>
          <Seat>seat different1</Seat>
        </Contest>
        <Contest>
          <BallotTitle>
            <Text language="en">Ballot Title same</Text>
          </BallotTitle>
          <Seat>seat different2</Seat>
        </Contest>
      </ContestCollection>
    """
    election_tree = etree.fromstring(root_string)
    self.validator.check(election_tree)

  def testEveryBallotTitleSeatPairIsUniqueByBallotTitle(self):
    root_string = """
      <ContestCollection>
        <Contest>
          <BallotTitle>
            <Text language="en">Ballot Title different1</Text>
          </BallotTitle>
          <Seat>seat same</Seat>
        </Contest>
        <Contest>
          <BallotTitle>
            <Text language="en">Ballot Title different2</Text>
          </BallotTitle>
          <Seat>seat same</Seat>
        </Contest>
      </ContestCollection>
    """
    election_tree = etree.fromstring(root_string)
    self.validator.check(election_tree)

  def testRaisesAnErrorIfBallotTitleSeatPairIsDuplicated(self):
    root_string = """
      <ContestCollection>
        <Contest>
          <BallotTitle>
            <Text language="en">Ballot Title same</Text>
          </BallotTitle>
          <Seat>duplicate seat</Seat>
        </Contest>
        <Contest>
          <BallotTitle>
            <Text language="en">Ballot Title same</Text>
          </BallotTitle>
          <Seat>duplicate seat</Seat>
        </Contest>
      </ContestCollection>
    """
    election_tree = etree.fromstring(root_string)
    with self.assertRaises(loggers.ElectionError):
      self.validator.check(election_tree)

  def test_duplicate_pair_message_names_duplicated_title_and_seat_fails(self):
    root_string = """
      <ContestCollection>
        <Contest objectId="cc0001">
          <BallotTitle>
            <Text language="en">Ballot Title same</Text>
          </BallotTitle>
          <Seat>duplicate seat</Seat>
        </Contest>
        <Contest objectId="cc0002">
          <BallotTitle>
            <Text language="en">Ballot Title same</Text>
          </BallotTitle>
          <Seat>duplicate seat</Seat>
        </Contest>
      </ContestCollection>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree)
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Multiple Contests found with the same BallotTitle ('Ballot Title"
        " same') and Seat ('duplicate seat').",
    )
    contest_ids = [
        contest.get("objectId")
        for contest in context.exception.log_entry[0].elements
    ]
    self.assertEqual(contest_ids, ["cc0001", "cc0002"])

  def testEmptyBallotTitleAndSeatIsValid(self):
    root_string = """
      <ContestCollection>
        <Contest/>
        <Contest/>
      </ContestCollection>
    """
    election_tree = etree.fromstring(root_string)
    self.validator.check(election_tree)

  def testEmptyBallotTitleButDuplicateSeatIsValid(self):
    root_string = """
      <ContestCollection>
        <Contest>
          <Seat>duplicate seat</Seat>
        </Contest>
        <Contest>
          <Seat>duplicate seat</Seat>
        </Contest>
      </ContestCollection>
    """
    election_tree = etree.fromstring(root_string)
    self.validator.check(election_tree)

  def test_election_rules_include_duplicate_ballot_title_seat_pair(self):
    self.assertIn(
        election_rules.DuplicateBallotTitleSeatPair,
        election_rules.ELECTION_RULES,
    )


class ContestHasMultipleOfficesTest(absltest.TestCase):

  def setUp(self):
    super(ContestHasMultipleOfficesTest, self).setUp()
    self.validator = election_rules.ContestHasMultipleOffices()

  def test_elements_returns_candidate_and_party_contests(self):
    elements = self.validator.elements()

    self.assertCountEqual(elements, ["CandidateContest", "PartyContest"])

  def test_one_office_valid_succeeds(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest>
              <OfficeIds>off-ar1-arb</OfficeIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    element = etree.fromstring(root_string)

    self.validator.check(element.find("Election//ContestCollection//Contest"))

  def test_multiple_offices_fail_warns(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="con123">
              <OfficeIds>off-ar1-ara off-ar1-arb</OfficeIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    element = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(element.find("Election//ContestCollection//Contest"))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Contest has more than one associated office.",
    )
    self.assertEqual(
        context.exception.log_entry[0].elements[0].get("objectId"),
        "con123",
    )

  def test_no_offices_fail_warns(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="con123">
              <OfficeIds></OfficeIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    element = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(element.find("Election//ContestCollection//Contest"))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Contest has no associated offices.",
    )
    self.assertEqual(
        context.exception.log_entry[0].elements[0].get("objectId"),
        "con123",
    )

  def test_election_rules_include_contest_has_multiple_offices(self):
    self.assertIn(
        election_rules.ContestHasMultipleOffices,
        election_rules.ELECTION_RULES,
    )


class VoteCountTypesCoherencyTest(parameterized.TestCase):

  def setUp(self):
    super(VoteCountTypesCoherencyTest, self).setUp()
    self.validator = election_rules.VoteCountTypesCoherency(
        schema_tree=_SUBTYPE_SCHEMA_TREE
    )

  def test_elements_includes_subtypes(self):
    elements = self.validator.elements()

    self.assertCountEqual(
        elements,
        [
            "Contest",
            "BallotMeasureContest",
            "CandidateContest",
            "PartyContest",
            "RetentionContest",
        ],
    )

  def test_invalid_not_in_party_contest_succeeds(self):
    contest = """
      <Contest xsi:type="PartyContest"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <BallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <OtherType>seats-leading</OtherType>
            </VoteCounts>
          </VoteCountsCollection>
        </BallotSelection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest))

  def test_invalid_not_in_party_contest_fails(self):
    contest = """
      <Contest xsi:type="PartyContest"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <BallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <OtherType>candidate-votes</OtherType>
            </VoteCounts>
          </VoteCountsCollection>
        </BallotSelection>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest))
    self.assertIn("candidate-votes", context.exception.log_entry[0].message)

  def test_invalid_not_in_candidate_contest_succeeds(self):
    contest = """
      <Contest xsi:type="CandidateContest"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <BallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <OtherType>candidate-votes</OtherType>
            </VoteCounts>
          </VoteCountsCollection>
        </BallotSelection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest))

  def test_non_invalid_vc_types_succeeds(self):
    # returns None if no VoteCount types
    contest = """
      <Contest xsi:type="CandidateContest"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <BallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <OtherType>total-percent</OtherType>
            </VoteCounts>
            <VoteCounts>
              <OtherType>some-future-vote-count-type</OtherType>
            </VoteCounts>
          </VoteCountsCollection>
        </BallotSelection>
      </Contest>
    """

    self.assertIsNone(self.validator.check(etree.fromstring(contest)))

  @parameterized.parameters(
      "seats-won",
      "seats-leading",
      "party-votes",
      "seats-no-election",
      "seats-total",
      "seats-delta",
      "seats-delta-mandate",
      "seats-delta-institutional",
  )
  def test_invalid_not_in_candidate_contest_fails(self, vc_type):
    contest = f"""
      <Contest objectId="pc1" xsi:type="CandidateContest"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <BallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <OtherType>{vc_type}</OtherType>
            </VoteCounts>
          </VoteCountsCollection>
        </BallotSelection>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest))
    self.assertIn(vc_type, context.exception.log_entry[0].message)
    self.assertEqual(
        context.exception.log_entry[0].elements[0].get("objectId"), "pc1"
    )

  def test_ballot_measure_contest_with_candidate_votes_succeeds(self):
    contest = """
      <Contest xsi:type="BallotMeasureContest"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <BallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <OtherType>candidate-votes</OtherType>
            </VoteCounts>
            <VoteCounts>
              <OtherType>seats-won</OtherType>
            </VoteCounts>
          </VoteCountsCollection>
        </BallotSelection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest))

  def test_party_type_in_candidate_contest_message_fails(self):
    contest = """
      <Contest xsi:type="CandidateContest"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <BallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <OtherType>seats-won</OtherType>
            </VoteCounts>
          </VoteCountsCollection>
        </BallotSelection>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "VoteCount types seats-won should not be nested in Candidate Contest",
    )

  def test_candidate_type_in_party_contest_message_fails(self):
    contest = """
      <Contest xsi:type="PartyContest"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <BallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <OtherType>candidate-votes</OtherType>
            </VoteCounts>
          </VoteCountsCollection>
        </BallotSelection>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "VoteCount types candidate-votes should not be nested in Party Contest",
    )

  def test_contest_without_xsi_type_succeeds(self):
    contest = """
      <Contest objectId="pc1" type="PartyContest">
        <BallotSelection objectId="ps1-0">
          <VoteCountsCollection>
            <VoteCounts>
              <OtherType>candidate-votes</OtherType>
            </VoteCounts>
          </VoteCountsCollection>
        </BallotSelection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest))

  def test_ballot_selection_without_vote_counts_collection_succeeds(self):
    contest = """
      <Contest objectId="pc1" xsi:type="CandidateContest"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <BallotSelection objectId="ps1-0"/>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest))

  def test_vote_counts_without_other_type_succeeds(self):
    contest = """
      <Contest xsi:type="CandidateContest"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <BallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
            </VoteCounts>
          </VoteCountsCollection>
        </BallotSelection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest))

  def test_election_rules_include_vote_count_types_coherency(self):
    self.assertIn(
        election_rules.VoteCountTypesCoherency,
        election_rules.ELECTION_RULES,
    )


class VoteCountValidSeatsDeltaTypesTest(parameterized.TestCase):

  def setUp(self):
    super(VoteCountValidSeatsDeltaTypesTest, self).setUp()
    schema_tree = etree.fromstring(b"""<?xml version="1.0" encoding="UTF-8"?>
      <xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
        <xs:element name="AggregateBallotSelection" type="SpecialBallotSelection"/>
        <xs:element name="BlankBallotSelection" type="SpecialBallotSelection"/>
        <xs:element name="NoneOfTheAboveBallotSelection" type="SpecialBallotSelection"/>
        <xs:element name="NullBallotSelection" type="SpecialBallotSelection"/>
      </xs:schema>
    """)
    self.validator = election_rules.VoteCountValidSeatsDeltaTypes(
        schema_tree=schema_tree
    )

  def test_elements_returns_expected_elements(self):
    self.assertCountEqual(
        self.validator.elements(),
        [
            "BallotSelection",
            "AggregateBallotSelection",
            "BlankBallotSelection",
            "NoneOfTheAboveBallotSelection",
            "NullBallotSelection",
        ],
    )

  def test_elements_includes_ballot_selection_subtypes(self):
    schema_tree = etree.fromstring(b"""
      <xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
        <xs:complexType abstract="true" name="BallotSelection"/>
        <xs:complexType name="CandidateSelection">
          <xs:complexContent>
            <xs:extension base="BallotSelection"/>
          </xs:complexContent>
        </xs:complexType>
        <xs:complexType name="PartySelection">
          <xs:complexContent>
            <xs:extension base="BallotSelection"/>
          </xs:complexContent>
        </xs:complexType>
      </xs:schema>
    """)
    validator = election_rules.VoteCountValidSeatsDeltaTypes(
        schema_tree=schema_tree
    )

    elements = validator.elements()

    self.assertCountEqual(
        elements, ["BallotSelection", "CandidateSelection", "PartySelection"]
    )

  def test_multiple_seats_delta_types_succeeds(self):
    ballot_selection = """
      <BallotSelection objectId="bs-0">
        <VoteCountsCollection>
          <VoteCounts>
            <OtherType>seats-delta-mandate</OtherType>
            <Type>other</Type>
          </VoteCounts>
          <VoteCounts>
            <OtherType>seats-delta-institutional</OtherType>
            <Type>other</Type>
          </VoteCounts>
        </VoteCountsCollection>
      </BallotSelection>
    """

    self.validator.check(etree.fromstring(ballot_selection))

  @parameterized.parameters("seats-delta-mandate", "seats-delta-institutional")
  def test_single_valid_seats_delta_type_succeeds(self, seats_delta_type):
    ballot_selection = f"""
      <BallotSelection objectId="bs-0">
        <VoteCountsCollection>
          <VoteCounts>
            <OtherType>{seats_delta_type}</OtherType>
            <Type>other</Type>
          </VoteCounts>
        </VoteCountsCollection>
      </BallotSelection>
    """

    self.validator.check(etree.fromstring(ballot_selection))

  @parameterized.parameters(
      "BallotSelection",
      "AggregateBallotSelection",
      "BlankBallotSelection",
      "NoneOfTheAboveBallotSelection",
      "NullBallotSelection",
  )
  def test_legacy_seats_delta_type_fails(self, selection_tag):
    ballot_selection = f"""
      <{selection_tag} objectId="bs-0">
        <VoteCountsCollection>
          <VoteCounts>
            <OtherType>seats-delta</OtherType>
            <Type>other</Type>
          </VoteCounts>
        </VoteCountsCollection>
      </{selection_tag}>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(ballot_selection))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Legacy VoteCounts type seats-delta is no longer supported as of"
        " July 1, 2026. Please update your implementation to use"
        " seats-delta-mandate and/or seats-delta-institutional.",
    )
    self.assertEqual(
        context.exception.log_entry[0].elements[0].get("objectId"), "bs-0"
    )
    self.assertEqual(
        context.exception.log_entry[0].elements[0].tag, selection_tag
    )

  def test_valid_other_vote_count_types_succeeds(self):
    ballot_selection = """
      <BallotSelection objectId="bs-0">
        <VoteCountsCollection>
          <VoteCounts>
            <Type>total</Type>
          </VoteCounts>
          <VoteCounts>
            <OtherType>seats-total</OtherType>
            <Type>other</Type>
          </VoteCounts>
        </VoteCountsCollection>
      </BallotSelection>
    """

    self.validator.check(etree.fromstring(ballot_selection))

  def test_no_vote_counts_collection_succeeds(self):
    ballot_selection = '<BallotSelection objectId="bs-0" />'

    self.validator.check(etree.fromstring(ballot_selection))

  def test_election_rules_include_vote_count_valid_seats_delta_types(self):
    self.assertIn(
        election_rules.VoteCountValidSeatsDeltaTypes,
        election_rules.ELECTION_RULES,
    )


class VoteCountsNotNegativeTest(parameterized.TestCase):

  def setUp(self):
    super().setUp()
    self.validator = election_rules.VoteCountsNotNegative()

  def test_registered_in_election_rules(self):
    self.assertIn(election_rules.VoteCountsNotNegative, rules.ELECTION_RULES)

  def test_elements_returns_vote_counts(self):
    self.assertEqual(self.validator.elements(), ["VoteCounts"])

  @parameterized.parameters("0", "-0", "0.0", "12", " 45.5 ")
  def test_zero_or_positive_count_succeeds(self, count):
    vote_counts = f"""
      <VoteCounts>
        <Type>total</Type>
        <Count>{count}</Count>
      </VoteCounts>
    """

    self.validator.check(etree.fromstring(vote_counts))

  @parameterized.parameters(
      "seats-delta",
      "seats-delta-mandate",
      "seats-delta-institutional",
  )
  def test_negative_seats_delta_count_succeeds(self, other_type):
    vote_counts = f"""
      <VoteCounts>
        <Type>other</Type>
        <OtherType>{other_type}</OtherType>
        <Count>-2</Count>
      </VoteCounts>
    """

    self.validator.check(etree.fromstring(vote_counts))

  @parameterized.parameters("total", "early", "election-day", "write-in")
  def test_negative_count_fails(self, vote_count_type):
    vote_counts = f"""
      <VoteCounts>
        <Type>{vote_count_type}</Type>
        <Count>-3</Count>
      </VoteCounts>
    """
    element = etree.fromstring(vote_counts)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(element)
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        f"VoteCounts of type '{vote_count_type}' has a negative Count of -3."
        " Only seats-delta, seats-delta-institutional, seats-delta-mandate"
        " VoteCounts can be negative.",
    )
    self.assertEqual(context.exception.log_entry[0].elements, [element])

  @parameterized.parameters(
      "seats-won",
      "seats-leading",
      "seats-no-election",
      "seats-total",
      "party-votes",
      "candidate-votes",
      "total-percent",
  )
  def test_negative_count_with_other_type_fails(self, other_type):
    vote_counts = f"""
      <VoteCounts>
        <Type>other</Type>
        <OtherType>{other_type}</OtherType>
        <Count>-0.5</Count>
      </VoteCounts>
    """
    element = etree.fromstring(vote_counts)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(element)
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        f"VoteCounts of type '{other_type}' has a negative Count of -0.5."
        " Only seats-delta, seats-delta-institutional, seats-delta-mandate"
        " VoteCounts can be negative.",
    )
    self.assertEqual(context.exception.log_entry[0].elements, [element])

  def test_negative_seats_delta_other_type_without_type_other_fails(self):
    vote_counts = """
      <VoteCounts>
        <Type>total</Type>
        <OtherType>seats-delta-mandate</OtherType>
        <Count>-1</Count>
      </VoteCounts>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(vote_counts))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "VoteCounts of type 'total' has a negative Count of -1. Only"
        " seats-delta, seats-delta-institutional, seats-delta-mandate"
        " VoteCounts can be negative.",
    )

  def test_missing_count_succeeds(self):
    vote_counts = """
      <VoteCounts>
        <Type>total</Type>
      </VoteCounts>
    """

    self.validator.check(etree.fromstring(vote_counts))

  def test_non_numeric_count_succeeds(self):
    vote_counts = """
      <VoteCounts>
        <Type>total</Type>
        <Count>-abc</Count>
      </VoteCounts>
    """

    self.validator.check(etree.fromstring(vote_counts))


class OfficeHasjurisdictionSameAsElectoralDistrictTest(absltest.TestCase):

  def setUp(self):
    super(OfficeHasjurisdictionSameAsElectoralDistrictTest, self).setUp()
    self.validator = (
        election_rules.OfficeHasjurisdictionSameAsElectoralDistrict()
    )

  def test_elements_returns_office(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["Office"])

  def test_valid_jurisdiction_and_electoral_district_succeeds(self):
    test_string = """
          <Office objectId="off2">
            <ElectoralDistrictId>gp1222</ElectoralDistrictId>
             <ExternalIdentifier>
               <Type>other</Type>
               <OtherType>jurisdiction-id</OtherType>
               <Value>gp1222</Value>
             </ExternalIdentifier>
          </Office>
        """
    element = etree.fromstring(test_string)

    self.validator.check(element)

  def test_invalid_jurisdiction_and_electoral_district_raises_info(self):
    test_string = """
          <Office objectId="off2">
            <ElectoralDistrictId>gp1222</ElectoralDistrictId>
             <ExternalIdentifier>
               <Type>other</Type>
               <OtherType>jurisdiction-id</OtherType>
               <Value>gp1234</Value>
             </ExternalIdentifier>
          </Office>
        """
    element = etree.fromstring(test_string)

    with self.assertRaises(loggers.ElectionInfo) as context:
      self.validator.check(element)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Office has electoral district different from jurisdiction.",
    )
    self.assertEqual(
        context.exception.log_entry[0].elements[0].get("objectId"), "off2"
    )

  def test_jurisdiction_with_surrounding_whitespace_matches_succeeds(self):
    test_string = """
          <Office objectId="off-fake">
            <ElectoralDistrictId>gp-fake</ElectoralDistrictId>
            <ExternalIdentifier>
              <Type>other</Type>
              <OtherType>jurisdiction-id</OtherType>
              <Value>  gp-fake  </Value>
            </ExternalIdentifier>
          </Office>
        """
    element = etree.fromstring(test_string)

    self.validator.check(element)

  def test_office_without_jurisdiction_succeeds(self):
    test_string = """
          <Office objectId="off-fake">
            <ElectoralDistrictId>gp-fake</ElectoralDistrictId>
          </Office>
        """
    element = etree.fromstring(test_string)

    self.validator.check(element)

  def test_office_with_multiple_jurisdictions_succeeds(self):
    test_string = """
          <Office objectId="off-fake">
            <ElectoralDistrictId>gp-fake-3</ElectoralDistrictId>
            <ExternalIdentifier>
              <Type>other</Type>
              <OtherType>jurisdiction-id</OtherType>
              <Value>gp-fake-1</Value>
            </ExternalIdentifier>
            <ExternalIdentifier>
              <Type>other</Type>
              <OtherType>jurisdiction-id</OtherType>
              <Value>gp-fake-2</Value>
            </ExternalIdentifier>
          </Office>
        """
    element = etree.fromstring(test_string)

    self.validator.check(element)

  def test_office_without_electoral_district_succeeds(self):
    test_string = """
          <Office objectId="off-fake">
            <ExternalIdentifier>
              <Type>other</Type>
              <OtherType>jurisdiction-id</OtherType>
              <Value>gp-fake</Value>
            </ExternalIdentifier>
          </Office>
        """
    element = etree.fromstring(test_string)

    self.validator.check(element)

  def test_jurisdiction_id_element_matches_electoral_district_succeeds(self):
    test_string = """
          <Office objectId="off-fake">
            <ElectoralDistrictId>gp-fake</ElectoralDistrictId>
            <JurisdictionId>gp-fake</JurisdictionId>
          </Office>
        """
    element = etree.fromstring(test_string)

    self.validator.check(element)

  def test_jurisdiction_id_element_differs_from_electoral_district_raises_info(
      self,
  ):
    test_string = """
          <Office objectId="off-fake">
            <ElectoralDistrictId>gp-fake-1</ElectoralDistrictId>
            <JurisdictionId>gp-fake-2</JurisdictionId>
          </Office>
        """
    element = etree.fromstring(test_string)

    with self.assertRaises(loggers.ElectionInfo) as context:
      self.validator.check(element)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Office has electoral district different from jurisdiction.",
    )

  def test_jurisdiction_id_element_takes_precedence_over_external_id_succeeds(
      self,
  ):
    test_string = """
          <Office objectId="off-fake">
            <ElectoralDistrictId>gp-fake-1</ElectoralDistrictId>
            <ExternalIdentifier>
              <Type>other</Type>
              <OtherType>jurisdiction-id</OtherType>
              <Value>gp-fake-2</Value>
            </ExternalIdentifier>
            <JurisdictionId>gp-fake-1</JurisdictionId>
          </Office>
        """
    element = etree.fromstring(test_string)

    self.validator.check(element)

  def test_election_rules_include_office_jurisdiction_same_as_district(self):
    self.assertIn(
        election_rules.OfficeHasjurisdictionSameAsElectoralDistrict,
        election_rules.ELECTION_RULES,
    )


class ContestHasValidContestStageTest(absltest.TestCase):

  def setUp(self):
    super(ContestHasValidContestStageTest, self).setUp()
    self.validator = election_rules.ContestHasValidContestStage(
        schema_tree=_SUBTYPE_SCHEMA_TREE
    )

  def test_elements_includes_subtypes(self):
    elements = self.validator.elements()

    self.assertCountEqual(
        elements,
        [
            "Contest",
            "BallotMeasureContest",
            "CandidateContest",
            "PartyContest",
            "RetentionContest",
        ],
    )

  def test_contest_has_valid_contest_stage_succeeds(self):
    root_string = """
     <Contest objectId="con-1">
       <ExternalIdentifier>
         <Type>other</Type>
         <OtherType>contest-stage</OtherType>
         <Value>preliminary</Value>
       </ExternalIdentifier>
      </Contest>
      """

    self.validator.check(etree.fromstring(root_string))

  def test_contest_has_invalid_contest_stage_fails(self):
    root_string = """
     <Contest objectId="con-2">
       <ExternalIdentifier>
         <Type>other</Type>
         <OtherType>contest-stage</OtherType>
         <Value>invalidconteststage</Value>
       </ExternalIdentifier>
      </Contest>
      """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(root_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "The contest has invalid contest-stage 'invalidconteststage'.",
    )
    self.assertEqual(
        context.exception.log_entry[0].elements[0].get("objectId"), "con-2"
    )

  def test_election_rules_include_contest_has_valid_contest_stage(self):
    self.assertIn(
        election_rules.ContestHasValidContestStage,
        election_rules.ELECTION_RULES,
    )


class ElectionStartDatesTest(absltest.TestCase):

  def setUp(self):
    super(ElectionStartDatesTest, self).setUp()
    self.validator = election_rules.ElectionStartDates()
    self.today = datetime.datetime.now(datetime.timezone.utc).date()

  def test_election_elements_succeeds(self):
    self.assertEqual(self.validator.elements(), ["Election"])

  def test_start_dates_are_not_flagged_if_not_in_the_past_succeeds(self):
    election_string = f"""
      <Election>
        <StartDate>{self.today + datetime.timedelta(days=1)}</StartDate>
      </Election>
    """
    election = etree.fromstring(election_string)

    self.validator.check(election)

  def test_a_warning_is_thrown_if_start_date_is_in_past_warns(self):
    election_string = f"""
      <Election>
        <StartDate>{self.today + datetime.timedelta(days=-1)}</StartDate>
      </Election>
    """
    election = etree.fromstring(election_string)

    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(election)

  def test_elections_with_no_start_date_element_succeeds(self):
    election_string = """
      <Election></Election>
    """

    self.validator.check(etree.fromstring(election_string))

  @freezegun.freeze_time("2022-01-01")
  def test_validator_reused_after_past_start_date_succeeds(self):
    past_election_string = """
      <Election>
        <StartDate>2021-01-01</StartDate>
      </Election>
    """
    future_election_string = """
      <Election>
        <StartDate>2023-01-01</StartDate>
      </Election>
    """
    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(etree.fromstring(past_election_string))

    self.validator.check(etree.fromstring(future_election_string))

    self.assertEmpty(self.validator.error_log)

  def test_election_rules_include_election_start_dates(self):
    self.assertIn(
        election_rules.ElectionStartDates,
        election_rules.ELECTION_RULES,
    )


class ElectionEndDatesInThePastTest(absltest.TestCase):

  def setUp(self):
    super(ElectionEndDatesInThePastTest, self).setUp()
    self.validator = election_rules.ElectionEndDatesInThePast()
    self.today = datetime.datetime.now(datetime.timezone.utc).date()

  def test_elements_returns_election(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["Election"])

  @freezegun.freeze_time("2022-01-01")
  def test_subsequent_contest_id_is_not_present_end_date_not_in_past_succeeds(
      self,
  ):
    election_string = """
      <Election>
        <ContestCollection>
          <Contest objectId="cc_fr_999_2"/>
        </ContestCollection>
        <StartDate>2012-01-01</StartDate>
        <EndDate>2023-01-01</EndDate>
      </Election>
    """

    self.validator.check(etree.fromstring(election_string))

  def test_subsequent_contest_id_is_not_present_end_date_in_past_warns(self):
    election_string = """
        <Election>
          <ContestCollection>
            <Contest objectId="cc_fr_999_2"/>
          </ContestCollection>
          <StartDate>2012-01-01</StartDate>
          <EndDate>2018-01-01</EndDate>
        </Election>
    """

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(etree.fromstring(election_string))
    self.assertIn(
        "The date 2018-01-01 is in the past",
        context.exception.log_entry[0].message,
    )

  def test_subsequent_contest_id_is_present_end_date_in_past_succeeds(self):
    election_string = """
        <Election>
          <ContestCollection>
            <Contest objectId="cc_fr_999_2">
              <SubsequentContestId>cc_fr_999_3</SubsequentContestId>
            </Contest>
          </ContestCollection>
          <StartDate>2012-01-01</StartDate>
          <EndDate>2018-01-01</EndDate>
        </Election>
    """

    self.validator.check(etree.fromstring(election_string))

  @freezegun.freeze_time("2022-01-01")
  def test_subsequent_contest_id_is_present_end_date_not_in_past_succeeds(self):
    election_string = """
        <Election>
          <ContestCollection>
            <Contest objectId="cc_fr_999_2">
              <SubsequentContestId>cc_fr_999_3</SubsequentContestId>
            </Contest>
          </ContestCollection>
          <StartDate>2012-01-01</StartDate>
          <EndDate>2023-03-01</EndDate>
        </Election>
    """

    self.validator.check(etree.fromstring(election_string))

  @freezegun.freeze_time("2022-01-01")
  def test_bounded_election_end_date_not_in_past_succeeds(self):
    election_string = """
      <Election>
        <ElectionDateType>bounded</ElectionDateType>
        <StartDate>2012-01-01</StartDate>
        <EndDate>2023-01-01</EndDate>
      </Election>
    """

    self.validator.check(etree.fromstring(election_string))

  def test_bounded_election_end_date_in_past_fails(self):
    election_string = """
      <Election>
        <ElectionDateType>bounded</ElectionDateType>
        <StartDate>2012-01-01</StartDate>
        <EndDate>2018-01-01</EndDate>
      </Election>
    """

    with self.assertRaises(loggers.ElectionError):
      self.validator.check(etree.fromstring(election_string))

  def test_bounded_election_end_date_in_past_canceled_election_succeeds(self):
    election_string = """
      <Election>
        <ElectionDateType>bounded</ElectionDateType>
        <ElectionDateStatus>canceled</ElectionDateStatus>
        <StartDate>2012-01-01</StartDate>
        <EndDate>2023-01-01</EndDate>
      </Election>
    """

    self.validator.check(etree.fromstring(election_string))

  def test_bounded_election_end_date_in_past_postponed_election_succeeds(self):
    election_string = """
      <Election>
        <ElectionDateType>bounded</ElectionDateType>
        <ElectionDateStatus>postponed</ElectionDateStatus>
        <StartDate>2012-01-01</StartDate>
        <EndDate>2023-01-01</EndDate>
      </Election>
    """

    self.validator.check(etree.fromstring(election_string))

  @freezegun.freeze_time("2022-01-01")
  def test_validator_reused_after_past_end_date_succeeds(self):
    past_election_string = """
      <Election>
        <ContestCollection>
          <Contest objectId="con-fake-1"/>
        </ContestCollection>
        <StartDate>2012-01-01</StartDate>
        <EndDate>2018-01-01</EndDate>
      </Election>
    """
    future_election_string = """
      <Election>
        <ContestCollection>
          <Contest objectId="con-fake-2"/>
        </ContestCollection>
        <StartDate>2012-01-01</StartDate>
        <EndDate>2023-01-01</EndDate>
      </Election>
    """
    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(etree.fromstring(past_election_string))

    self.validator.check(etree.fromstring(future_election_string))

    self.assertEmpty(self.validator.error_log)

  def test_election_rules_include_election_end_dates_in_the_past(self):
    self.assertIn(
        election_rules.ElectionEndDatesInThePast,
        election_rules.ELECTION_RULES,
    )


class ElectionEndDatesOccurAfterStartDatesTest(absltest.TestCase):

  def setUp(self):
    super(ElectionEndDatesOccurAfterStartDatesTest, self).setUp()
    self.validator = election_rules.ElectionEndDatesOccurAfterStartDates()
    self.today = datetime.datetime.now(datetime.timezone.utc).date()

  def test_election_elements_succeeds(self):
    self.assertEqual(self.validator.elements(), ["Election"])

  def test_end_dates_are_not_flagged_if_the_order_is_right_succeeds(self):
    election_string = f"""
      <Election>
        <StartDate>{self.today + datetime.timedelta(days=1)}</StartDate>
        <EndDate>{self.today + datetime.timedelta(days=2)}</EndDate>
      </Election>
    """
    election = etree.fromstring(election_string)

    self.validator.check(election)

  def test_an_error_is_thrown_if_end_date_is_before_start_date_fails(self):
    election_string = f"""
      <Election>
        <StartDate>{self.today + datetime.timedelta(days=2)}</StartDate>
        <EndDate>{self.today + datetime.timedelta(days=1)}</EndDate>
      </Election>
    """
    election = etree.fromstring(election_string)

    with self.assertRaises(loggers.ElectionError):
      self.validator.check(election)

  def test_elections_with_no_end_date_element_succeeds(self):
    election_string = """
      <Election>
        <StartDate>2012-01-01</StartDate>
      </Election>
    """

    self.validator.check(etree.fromstring(election_string))

  def test_validator_reused_after_end_date_before_start_date_succeeds(self):
    invalid_election_string = """
      <Election>
        <StartDate>2023-01-02</StartDate>
        <EndDate>2023-01-01</EndDate>
      </Election>
    """
    valid_election_string = """
      <Election>
        <StartDate>2023-01-01</StartDate>
        <EndDate>2023-01-02</EndDate>
      </Election>
    """
    with self.assertRaises(loggers.ElectionError):
      self.validator.check(etree.fromstring(invalid_election_string))

    self.validator.check(etree.fromstring(valid_election_string))

    self.assertEmpty(self.validator.error_log)

  def test_election_rules_include_election_end_dates_after_start_dates(self):
    self.assertIn(
        election_rules.ElectionEndDatesOccurAfterStartDates,
        election_rules.ELECTION_RULES,
    )


class ElectionDatesSpanContestDatesTest(absltest.TestCase):

  def setUp(self):
    super(ElectionDatesSpanContestDatesTest, self).setUp()
    self.validator = election_rules.ElectionDatesSpanContestDates()

  def test_elements_returns_election_report(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["ElectionReport"])

  def test_multiple_contests_outside_election_dates_reports_every_contest(self):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-fake">
          <StartDate>2023-05-20</StartDate>
          <EndDate>2023-05-30</EndDate>
          <ContestCollection>
            <Contest objectId="contest-fake-1" xsi:type="CandidateContest">
              <StartDate>2023-05-19</StartDate>
              <EndDate>2023-05-25</EndDate>
            </Contest>
            <Contest objectId="contest-fake-2" xsi:type="CandidateContest">
              <StartDate>2023-05-21</StartDate>
              <EndDate>2023-05-31</EndDate>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(election_report_string))

    messages = [entry.message for entry in context.exception.log_entry]
    self.assertEqual(
        messages,
        [
            (
                "Contest contest-fake-1 with start date 2023-05-19 occurs"
                " before Election election-fake with start date 2023-05-20."
                " Election start date should be on or before any Contest start"
                " date."
            ),
            (
                "Contest contest-fake-2 with end date 2023-05-31 occurs after"
                " Election election-fake with end date 2023-05-30. Election end"
                " date should be on or after any Contest end date."
            ),
        ],
    )

  def test_election_with_no_dates_succeeds(self):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <OfficeIds>office-1</OfficeIds>
              <PrimaryPartyIds>party-1</PrimaryPartyIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    self.validator.check(etree.fromstring(election_report_string))
    self.assertEmpty(self.validator.error_log)

  def test_elections_with_missing_dates_succeeds(self):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <StartDate>2023-05-30</StartDate>
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <OfficeIds>office-1</OfficeIds>
              <PrimaryPartyIds>party-1</PrimaryPartyIds>
            </Contest>
          </ContestCollection>
        </Election>
        <Election objectId="election-2">
          <EndDate>2023-05-20</EndDate>
          <ContestCollection>
            <Contest objectId="contest-2" xsi:type="CandidateContest">
              <OfficeIds>office-2</OfficeIds>
              <PrimaryPartyIds>party-1</PrimaryPartyIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    self.validator.check(etree.fromstring(election_report_string))
    self.assertEmpty(self.validator.error_log)

  def test_election_with_no_contest_dates_succeeds(self):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <StartDate>2023-05-30</StartDate>
          <EndDate>2023-05-30</EndDate>
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <OfficeIds>office-1</OfficeIds>
              <PrimaryPartyIds>party-1</PrimaryPartyIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    self.validator.check(etree.fromstring(election_report_string))
    self.assertEmpty(self.validator.error_log)

  def test_election_with_contest_missing_end_date_fails(self):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <StartDate>2023-05-20</StartDate>
          <EndDate>2023-05-30</EndDate>
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <OfficeIds>office-1</OfficeIds>
              <PrimaryPartyIds>party-1</PrimaryPartyIds>
              <StartDate>2023-05-19</StartDate>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(election_report_string))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Contest contest-1 with start date 2023-05-19 occurs before Election"
        " election-1 with start date 2023-05-20. Election start date should be"
        " on or before any Contest start date.",
    )

  def test_election_with_contest_missing_start_date_fails(self):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <StartDate>2023-05-20</StartDate>
          <EndDate>2023-05-30</EndDate>
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <OfficeIds>office-1</OfficeIds>
              <PrimaryPartyIds>party-1</PrimaryPartyIds>
              <EndDate>2023-05-31</EndDate>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(election_report_string))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Contest contest-1 with end date 2023-05-31 occurs after Election"
        " election-1 with end date 2023-05-30. Election end date should be on"
        " or after any Contest end date.",
    )

  def test_election_with_invalid_contest_start_date_fails(self):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <StartDate>2023-05-20</StartDate>
          <EndDate>2023-05-30</EndDate>
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <OfficeIds>office-1</OfficeIds>
              <PrimaryPartyIds>party-1</PrimaryPartyIds>
              <StartDate>2023-05-19</StartDate>
              <EndDate>2023-05-30</EndDate>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(election_report_string))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Contest contest-1 with start date 2023-05-19 occurs before Election"
        " election-1 with start date 2023-05-20. Election start date should be"
        " on or before any Contest start date.",
    )

  def test_election_with_invalid_contest_end_date_fails(self):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <StartDate>2023-05-20</StartDate>
          <EndDate>2023-05-30</EndDate>
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <OfficeIds>office-1</OfficeIds>
              <PrimaryPartyIds>party-1</PrimaryPartyIds>
              <StartDate>2023-05-20</StartDate>
              <EndDate>2023-05-31</EndDate>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(election_report_string))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Contest contest-1 with end date 2023-05-31 occurs after Election"
        " election-1 with end date 2023-05-30. Election end date should be on"
        " or after any Contest end date.",
    )

  def test_election_with_canceled_contest_end_date_after_than_election_end_date_succeeds(
      self,
  ):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <StartDate>2023-05-20</StartDate>
          <EndDate>2023-05-30</EndDate>
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <ContestDateStatus>canceled</ContestDateStatus>
              <OfficeIds>office-1</OfficeIds>
              <PrimaryPartyIds>party-1</PrimaryPartyIds>
              <StartDate>2023-05-20</StartDate>
              <EndDate>2023-05-31</EndDate>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    self.validator.check(etree.fromstring(election_report_string))
    self.assertEmpty(self.validator.error_log)

  def test_election_with_valid_contest_dates_succeeds(self):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <StartDate>2023-05-20</StartDate>
          <EndDate>2023-05-30</EndDate>
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <OfficeIds>office-1</OfficeIds>
              <PrimaryPartyIds>party-1</PrimaryPartyIds>
              <StartDate>2023-05-21</StartDate>
              <EndDate>2023-05-30</EndDate>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    self.validator.check(etree.fromstring(election_report_string))
    self.assertEmpty(self.validator.error_log)

  def test_election_without_start_date_ignores_earlier_contest_start_dates_succeeds(
      self,
  ):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-fake">
          <EndDate>2023-05-30</EndDate>
          <ContestCollection>
            <Contest objectId="contest-fake-1" xsi:type="CandidateContest">
              <StartDate>2023-05-25</StartDate>
              <EndDate>2023-05-30</EndDate>
            </Contest>
            <Contest objectId="contest-fake-2" xsi:type="CandidateContest">
              <StartDate>2023-05-21</StartDate>
              <EndDate>2023-05-30</EndDate>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    self.validator.check(etree.fromstring(election_report_string))

    self.assertEmpty(self.validator.error_log)

  def test_election_rules_include_election_dates_span_contest_dates(self):
    self.assertIn(
        election_rules.ElectionDatesSpanContestDates,
        election_rules.ELECTION_RULES,
    )


class ElectionTypesTest(absltest.TestCase):

  def setUp(self):
    super().setUp()
    self.validator = election_rules.ElectionTypesAreCompatible()

  def test_elements_returns_election(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["Election"])

  def test_election_types_incompatible_primary_fails(self):
    election_string = """
      <Election>
        <Type>primary</Type>
        <Type>general</Type>
      </Election>
      """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(election_string))
    self.assertIn(
        "Election element has incompatible election-type values.",
        context.exception.log_entry[0].message,
    )

  def test_election_types_incompatible_partisan_primary_open_fails(
      self,
  ):
    election_string = """
      <Election>
        <Type>partisan-primary-open</Type>
        <Type>general</Type>
      </Election>
      """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(election_string))
    self.assertIn(
        "Election element has incompatible election-type values.",
        context.exception.log_entry[0].message,
    )

  def test_election_types_incompatible_partisan_primary_closed_fails(
      self,
  ):
    election_string = """
      <Election>
        <Type>partisan-primary-closed</Type>
        <Type>general</Type>
      </Election>
      """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(election_string))
    self.assertIn(
        "Election element has incompatible election-type values.",
        context.exception.log_entry[0].message,
    )

  def test_allows_if_election_types_compatible_succeeds(self):
    election_string = """
      <Election>
        <Type>general</Type>
        <Type>runoff</Type>
      </Election>
      """

    self.validator.check(etree.fromstring(election_string))

  def test_election_rules_include_election_types_are_compatible(self):
    self.assertIn(
        election_rules.ElectionTypesAreCompatible,
        election_rules.ELECTION_RULES,
    )


class ElectionTypesAndCandidateContestTypesAreCompatibleTest(absltest.TestCase):

  def setUp(self):
    super(ElectionTypesAndCandidateContestTypesAreCompatibleTest, self).setUp()
    self.validator = (
        election_rules.ElectionTypesAndCandidateContestTypesAreCompatible()
    )

  def test_elements_returns_election(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["Election"])

  def test_election_includes_contest_with_no_types_succeeds(self):
    election_report_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <Type>primary</Type>
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <Name>Contest with Missing Type</Name>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election = etree.fromstring(election_report_string).find("Election")

    self.validator.check(election)

  def test_general_election_with_primary_contest_fails(self):
    election_report_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <Type>general</Type>
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <Name>Primary Contest</Name>
              <Type>partisan-primary-closed</Type>
              <Type>runoff</Type>
            </Contest>
            <Contest objectId="contest-2" xsi:type="CandidateContest">
              <Name>Special General Contest</Name>
              <Type>special</Type>
              <Type>general</Type>
            </Contest>
            <Contest objectId="contest-3" xsi:type="BallotMeasureContest">
              <Name>Ballot Measure Contest</Name>
              <Type>ballot-measure</Type>
            </Contest>
            <Contest objectId="contest-4" xsi:type="PartyContest">
              <Name>Party Contest</Name>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election = etree.fromstring(election_report_string).find("Election")

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election)
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Election election-1 includes CandidateContest contest-1 with"
        " incompatible type(s). General elections cannot include primary"
        " contests.",
    )

  def test_primary_election_with_general_contest_fails(self):
    election_report_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <Type>special</Type>
          <Type>primary</Type>
          <Type>runoff</Type>
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <Name>General Runoff Contest</Name>
              <Type>general</Type>
              <Type>runoff</Type>
            </Contest>
            <Contest objectId="contest-2" xsi:type="CandidateContest">
              <Name>Open Primary Contest</Name>
              <Type>partisan-primary-open</Type>
            </Contest>
            <Contest objectId="contest-3" xsi:type="CandidateContest">
              <Name>Closed Primary Contest</Name>
              <Type>partisan-primary-closed</Type>
            </Contest>
            <Contest objectId="contest-4" xsi:type="CandidateContest">
              <Name>Primary Contest</Name>
              <Type>primary</Type>
            </Contest>
            <Contest objectId="contest-5" xsi:type="BallotMeasureContest">
              <Name>Ballot Measure Contest</Name>
              <Type>ballot-measure</Type>
            </Contest>
            <Contest objectId="contest-6" xsi:type="PartyContest">
              <Name>Party Contest</Name>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election = etree.fromstring(election_report_string).find("Election")

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election)
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Election election-1 includes CandidateContest contest-1 with"
        " incompatible type(s). Primary elections cannot include general"
        " contests.",
    )

  def test_primary_election_with_primary_contests_succeeds(self):
    election_report_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <Type>primary</Type>
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <Name>Open Primary Contest</Name>
              <Type>partisan-primary-open</Type>
            </Contest>
            <Contest objectId="contest-2" xsi:type="CandidateContest">
              <Name>Closed Primary Contest</Name>
              <Type>partisan-primary-closed</Type>
            </Contest>
            <Contest objectId="contest-3" xsi:type="CandidateContest">
              <Name>Primary Contest</Name>
              <Type>primary</Type>
            </Contest>
            <Contest objectId="contest-4" xsi:type="BallotMeasureContest">
              <Name>Ballot Measure Contest</Name>
              <Type>ballot-measure</Type>
            </Contest>
            <Contest objectId="contest-5" xsi:type="PartyContest">
              <Name>Party Contest</Name>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election = etree.fromstring(election_report_string).find("Election")

    self.validator.check(election)

  def test_general_election_with_general_contests_succeeds(self):
    election_report_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <Type>general</Type>
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <Name>General Contest</Name>
              <Type>general</Type>
            </Contest>
            <Contest objectId="contest-2" xsi:type="CandidateContest">
              <Name>General Runoff Contest</Name>
              <Type>general</Type>
              <Type>runoff</Type>
            </Contest>
            <Contest objectId="contest-3" xsi:type="CandidateContest">
              <Name>Special Runoff Contest</Name>
              <Type>special</Type>
              <Type>runoff</Type>
            </Contest>
            <Contest objectId="contest-4" xsi:type="BallotMeasureContest">
              <Name>Ballot Measure Contest</Name>
              <Type>ballot-measure</Type>
            </Contest>
            <Contest objectId="contest-5" xsi:type="PartyContest">
              <Name>Party Contest</Name>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election = etree.fromstring(election_report_string).find("Election")

    self.validator.check(election)

  def test_election_rules_include_election_and_contest_types_compatible(self):
    self.assertIn(
        election_rules.ElectionTypesAndCandidateContestTypesAreCompatible,
        election_rules.ELECTION_RULES,
    )


class DateStatusTest(absltest.TestCase):

  def setUp(self):
    super(DateStatusTest, self).setUp()
    self.validator = election_rules.DateStatusMatches()

  def test_election_elements_succeeds(self):
    self.assertEqual(self.validator.elements(), ["Election"])

  def test_election_with_no_status_succeeds(self):
    self.validator.check(etree.fromstring('<Election objectId="el_1"/>'))

  def test_election_with_no_contests_succeeds(self):
    election_report = """
      <Election>
        <ElectionDateStatus>canceled</ElectionDateStatus>
      </Election>
    """

    self.validator.check(etree.fromstring(election_report))

  def test_election_with_matching_contests_succeeds(self):
    election_report = """
      <Election>
        <ContestCollection>
          <Contest>
            <ContestDateStatus>canceled</ContestDateStatus>
          </Contest>
        </ContestCollection>
        <ElectionDateStatus>canceled</ElectionDateStatus>
      </Election>
    """

    self.validator.check(etree.fromstring(election_report))

  def test_handles_missing_status_as_confirmed_succeeds(self):
    election_report = """
      <Election>
        <ContestCollection>
          <Contest>
            <ContestDateStatus></ContestDateStatus>
          </Contest>
        </ContestCollection>
        <ElectionDateStatus>confirmed</ElectionDateStatus>
      </Election>
    """

    self.validator.check(etree.fromstring(election_report))

  def test_postponed_election_with_empty_contest_statuses_warns(self):
    election_report = """
      <Election objectId="el_1">
        <ContestCollection>
          <Contest>
            <ContestDateStatus></ContestDateStatus>
          </Contest>
        </ContestCollection>
        <ElectionDateStatus>postponed</ElectionDateStatus>
      </Election>
    """

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(etree.fromstring(election_report))
    self.assertIn(
        "All contests on election el_1 have a date status of confirmed, but "
        "the election has a date status of postponed.",
        context.exception.log_entry[0].message,
    )

  def test_confirmed_election_with_canceled_contests_warns(self):
    election_report = """
      <Election objectId="el_1">
        <ContestCollection>
          <Contest>
            <ContestDateStatus>canceled</ContestDateStatus>
          </Contest>
        </ContestCollection>
        <ElectionDateStatus>confirmed</ElectionDateStatus>
      </Election>
    """

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(etree.fromstring(election_report))
    self.assertIn(
        "All contests on election el_1 have a date status of canceled, but "
        "the election has a date status of confirmed.",
        context.exception.log_entry[0].message,
    )

  def test_contests_with_different_statuses_raises_info(self):
    election_report = """
      <Election objectId="el_1">
        <ContestCollection>
          <Contest>
            <ContestDateStatus>confirmed</ContestDateStatus>
          </Contest>
          <Contest>
            <ContestDateStatus>canceled</ContestDateStatus>
          </Contest>
        </ContestCollection>
        <ElectionDateStatus>confirmed</ElectionDateStatus>
      </Election>
    """

    with self.assertRaises(loggers.ElectionInfo) as context:
      self.validator.check(etree.fromstring(election_report))
    self.assertIn(
        "There are multiple date statuses present for the contests on "
        "election el_1.  This may be correct, but is an unusal case.  Please "
        "confirm.",
        context.exception.log_entry[0].message,
    )

  def test_election_rules_include_date_status_matches(self):
    self.assertIn(
        election_rules.DateStatusMatches,
        election_rules.ELECTION_RULES,
    )


class ValidateInfoUriAnnotationTest(absltest.TestCase):

  def setUp(self):
    super(ValidateInfoUriAnnotationTest, self).setUp()
    self.validator = election_rules.ValidateInfoUriAnnotation()

  def test_elements_returns_info_uri(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["InfoUri"])

  def test_make_sure_valid_info_uri_succeeds(self):
    contest_string = """
        <InfoUri Annotation="fulltext">
          https://example-government.gov/ballot-measures/California_Proposition_12_2018
        </InfoUri>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_invalid_info_uri_fails(self):
    contest_string = """
        <InfoUri Annotation="logo">
          https://example-government.gov/ballot-measures/California_Proposition_12_2018
        </InfoUri>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertEqual(
        context.exception.log_entry[0].message, "logo is an invalid annotation."
    )

  def test_election_rules_include_validate_info_uri_annotation(self):
    self.assertIn(
        election_rules.ValidateInfoUriAnnotation,
        election_rules.ELECTION_RULES,
    )


class FullTextMaxLengthTest(absltest.TestCase):

  def setUp(self):
    super(FullTextMaxLengthTest, self).setUp()
    self.validator = election_rules.FullTextMaxLength()

  def test_elements_returns_full_text(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["FullText"])

  def test_full_text_is_below_limit_succeeds(self):
    contest_string = """
        <FullText>
          <Text language="en">Short full text of a ballot measure</Text>
          <Text language="it">Breve testo completo di un referendum</Text>
        </FullText>
    """
    element = etree.fromstring(contest_string)

    self.validator.check(element)

  def test_full_text_with_no_text_strings_succeeds(self):
    contest_string_no_full_text = """
      <FullText>
      </FullText>
    """
    element = etree.fromstring(contest_string_no_full_text)

    self.validator.check(element)

  def test_text_is_too_long_warns(self):
    contest_string = f"""
      <FullText>
        <Text language="en">Long text continues...{'x' * 30000}</Text>
      </FullText>
        """

    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(etree.fromstring(contest_string))

  def test_any_text_is_too_long_warns(self):
    contest_string = f"""
      <FullText>
        <Text language="en">Short full text of a ballot measure</Text>
        <Text language="es">Long text continues...{'x' * 30000}</Text>
      </FullText>
        """

    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(etree.fromstring(contest_string))

  def test_text_exactly_at_limit_succeeds(self):
    full_text = "x" * 30000
    contest_string = f"""
      <FullText>
        <Text language="en">{full_text}</Text>
      </FullText>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_text_one_character_over_limit_message_warns(self):
    full_text = "x" * 30001
    contest_string = f"""
      <FullText>
        <Text language="en">{full_text}</Text>
      </FullText>
    """
    element = etree.fromstring(contest_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(element)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "FullText is longer than 30000 characters. Please remove and include a"
        " link to the full text via InfoUri with Annotation 'fulltext'.",
    )
    self.assertEqual(context.exception.log_entry[0].elements, [element])

  def test_election_rules_include_full_text_max_length(self):
    self.assertIn(
        election_rules.FullTextMaxLength,
        election_rules.ELECTION_RULES,
    )


class FullTextOrBallotTextTest(absltest.TestCase):

  def setUp(self):
    super(FullTextOrBallotTextTest, self).setUp()
    self.validator = election_rules.FullTextOrBallotText(
        schema_tree=_SUBTYPE_SCHEMA_TREE
    )

  def test_elements_includes_subtypes(self):
    elements = self.validator.elements()

    self.assertCountEqual(
        elements, ["BallotMeasureContest", "RetentionContest"]
    )

  def test_ballot_text_with_long_full_text_succeeds(self):
    contest_string = f"""
        <BallotMeasureContest>
          <BallotText>
            <Text language="en">Should the measure be enacted?</Text>
          </BallotText>
          <FullText>
            <Text language="en">Long ballot measure text continues... {'x' * 2500}</Text>
          </FullText>
        </BallotMeasureContest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_ballot_text_with_short_full_text_succeeds(self):
    contest_string = """
        <BallotMeasureContest>
          <BallotText>
            <Text language="en">Should the measure be enacted?</Text>
          </BallotText>
          <FullText>
            <Text language="en">Shorter but still valid full measure text</Text>
          </FullText>
        </BallotMeasureContest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_ballot_text_with_no_full_text_succeeds(self):
    contest_string = """
        <BallotMeasureContest>
          <BallotText>
            <Text language="en">Should the measure be enacted?</Text>
          </BallotText>
        </BallotMeasureContest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_missing_ballot_text_element_with_short_full_text_warns(self):
    contest_string = """
        <BallotMeasureContest>
          <FullText>
            <Text language="en">Should the measure be enacted?</Text>
          </FullText>
        </BallotMeasureContest>
    """

    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(etree.fromstring(contest_string))

  def test_language_mismatch_with_short_full_text_warns(self):
    contest_string = """
        <BallotMeasureContest>
          <BallotText>
            <Text language="en">Should the measure be enacted?</Text>
          </BallotText>
          <FullText>
            <Text language="es">¿Se debe promulgar la medida?</Text>
          </FullText>
        </BallotMeasureContest>
    """

    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(etree.fromstring(contest_string))

  def test_language_mismatch_with_long_full_text_succeeds(self):
    contest_string = f"""
        <BallotMeasureContest>
          <BallotText>
            <Text language="en">Should the measure be enacted?</Text>
          </BallotText>
          <FullText>
            <Text language="es">El texto de medida continúa...{'x' * 2500}</Text>
          </FullText>
        </BallotMeasureContest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_missing_ballot_text_with_short_full_text_warns(self):
    contest_string = """
        <BallotMeasureContest>
          <BallotText></BallotText>
          <FullText>
            <Text language="en">Should the measure be enacted?</Text>
          </FullText>
        </BallotMeasureContest>
    """

    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(etree.fromstring(contest_string))

  def test_missing_ballot_text_element_with_long_full_text_succeeds(self):
    contest_string = f"""
        <BallotMeasureContest>
          <FullText>
            <Text language="en">Long ballot text continues... {'x' * 2500}</Text>
          </FullText>
        </BallotMeasureContest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_missing_ballot_text_and_full_measure_text_elements_succeeds(self):
    contest_string = """
        <BallotMeasureContest>
        </BallotMeasureContest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_missing_ballot_text_with_full_text_at_cutoff_length_succeeds(self):
    full_text = "x" * 2500
    contest_string = f"""
        <BallotMeasureContest>
          <FullText>
            <Text language="en">{full_text}</Text>
          </FullText>
        </BallotMeasureContest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_missing_ballot_text_with_full_text_below_cutoff_message_warns(self):
    full_text = "x" * 2499
    contest_string = f"""
        <BallotMeasureContest>
          <FullText>
            <Text language="en">{full_text}</Text>
          </FullText>
        </BallotMeasureContest>
    """

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Language: en.  BallotText is missing but FullText is present for the"
        " same language. Please confirm that FullText contains only"
        " supplementary text and not text on the ballot itself.",
    )

  def test_election_rules_include_full_text_or_ballot_text(self):
    self.assertIn(
        election_rules.FullTextOrBallotText,
        election_rules.ELECTION_RULES,
    )


class BallotTitleTest(absltest.TestCase):

  def setUp(self):
    super(BallotTitleTest, self).setUp()
    self.validator = election_rules.BallotTitle(
        schema_tree=_SUBTYPE_SCHEMA_TREE
    )

  def test_elements_includes_subtypes(self):
    elements = self.validator.elements()

    self.assertCountEqual(
        elements, ["BallotMeasureContest", "RetentionContest"]
    )

  def test_ballot_title_shorter_than_ballot_text_succeeds(self):
    contest_string = """
        <BallotMeasureContest>
          <BallotTitle>
            <Text language="en">State Consitution Minimum Wage Referendum 2020</Text>
          </BallotTitle>
          <BallotText>
            <Text language="en">Should the state constitution be ammended to establish a minimum wage of $12/hour by 2030?</Text>
          </BallotText>
        </BallotMeasureContest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_language_mismatch_warns(self):
    contest_string = """
        <BallotMeasureContest>
          <BallotTitle>
            <Text language="en">State Consitution Minimum Wage Referendum 2020</Text>
          </BallotTitle>
          <BallotText>
            <Text language="es">Should the state constitution be ammended to establish a minimum wage of $12/hour by 2030?</Text>
          </BallotText>
        </BallotMeasureContest>
    """

    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(etree.fromstring(contest_string))

  def test_extra_ballot_text_language_succeeds(self):
    contest_string = """
        <BallotMeasureContest>
          <BallotTitle>
            <Text language="en">State Consitution Minimum Wage Referendum 2020</Text>
          </BallotTitle>
          <BallotText>
            <Text language="en">Should the state constitution be ammended to establish a minimum wage of $12/hour by 2030?</Text>
            <Text language="es">¿Debería modificarse la constitución estatal para establecer un salario mínimo de $ 12 / hora para 2030?</Text>
          </BallotText>
        </BallotMeasureContest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_extra_ballot_title_language_warns(self):
    contest_string = """
        <BallotMeasureContest>
          <BallotTitle>
            <Text language="en">State Consitution Minimum Wage Referendum 2020</Text>
            <Text language="es">Referéndum de Salario Mínimo de la Consorción Estatal 2020</Text>
          </BallotTitle>
          <BallotText>
            <Text language="en">Should the state constitution be ammended to establish a minimum wage of $12/hour by 2030?</Text>
          </BallotText>
        </BallotMeasureContest>
    """

    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(etree.fromstring(contest_string))

  def test_ballot_title_includes_ballot_text_warns(self):
    contest_string = """
        <BallotMeasureContest>
          <BallotTitle>
            <Text language="en">Should the state constitution be ammended to establish a minimum wage of $12/hour by 2030?</Text>
          </BallotTitle>
        </BallotMeasureContest>
    """

    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(etree.fromstring(contest_string))

  def test_missing_ballot_title_fails(self):
    contest_string = """
        <BallotMeasureContest>
          <BallotText>
            <Text language="en">Should the state constitution be ammended to establish a minimum wage of $12/hour by 2030?</Text>
          </BallotText>
        </BallotMeasureContest>
    """

    with self.assertRaises(loggers.ElectionError):
      self.validator.check(etree.fromstring(contest_string))

  def test_missing_ballot_text_message_warns(self):
    contest_string = """
        <BallotMeasureContest>
          <BallotTitle>
            <Text language="en">Fake Referendum</Text>
          </BallotTitle>
        </BallotMeasureContest>
    """
    element = etree.fromstring(contest_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(element)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "BallotText is missing. Please confirm that the ballot text/question"
        " is not in BallotTitle.",
    )
    self.assertEqual(context.exception.log_entry[0].elements, [element])

  def test_ballot_title_same_length_as_ballot_text_succeeds(self):
    contest_string = """
        <BallotMeasureContest>
          <BallotTitle>
            <Text language="en">Fake Title</Text>
          </BallotTitle>
          <BallotText>
            <Text language="en">Fake Text?</Text>
          </BallotText>
        </BallotMeasureContest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_language_mismatch_message_warns(self):
    contest_string = """
        <BallotMeasureContest>
          <BallotTitle>
            <Text language="en">Fake Title</Text>
          </BallotTitle>
          <BallotText>
            <Text language="es">Texto falso de la medida</Text>
          </BallotText>
        </BallotMeasureContest>
    """

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Language: en. BallotText is missing or shorter than  Please confirm"
        " that the ballot text/question is not in BallotTitle.",
    )

  def test_election_rules_include_ballot_title(self):
    self.assertIn(
        election_rules.BallotTitle,
        election_rules.ELECTION_RULES,
    )


class ImproperCandidateContestTest(absltest.TestCase):

  def setUp(self):
    super().setUp()
    self.validator = election_rules.ImproperCandidateContest()

  def test_elements_returns_tree(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["tree"])

  # _gather_contest_candidates test
  def test_list_of_candidate_ids_in_given_contest_succeeds(self):
    contest = """
      <Contest objectId="con987">
        <BallotSelection>
          <CandidateIds>can123 can987</CandidateIds>
        </BallotSelection>
        <BallotSelection>
          <CandidateIds>can456</CandidateIds>
        </BallotSelection>
      </Contest>
    """
    contest_elem = etree.fromstring(contest)
    expected_ids = ["can123", "can987", "can456"]
    actual_ids = self.validator._gather_contest_candidates(contest_elem)

    self.assertEqual(actual_ids, expected_ids)

  # _gather_invalid_candidates test
  def test_candidate_ids_that_appear_to_be_ballot_selections_succeeds(
      self,
  ):
    candidate_election = """
      <ElectionReport>
        <Election>
          <CandidateCollection>
            <Candidate objectId="can123">
              <BallotName>
                <Text language="en">Yes</Text>
              </BallotName>
            </Candidate>
            <Candidate objectId="can456">
              <BallotName>
                <Text language="en">Larry David</Text>
              </BallotName>
            </Candidate>
            <Candidate objectId="can789">
              <BallotName>
                <Text language="es">No</Text>
              </BallotName>
            </Candidate>
          </CandidateCollection>
        </Election>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(candidate_election)
    expected_cand = ["can123"]
    actual_cand = self.validator._gather_invalid_candidates()

    self.assertEqual(actual_cand, expected_cand)

  # check tests
  def test_candidates_dont_have_typical_ballot_selection_options_as_name_succeeds(
      self,
  ):
    candidate_election = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest xsi:type="CandidateContest">
              <BallotSelection>
                <CandidateIds>can123</CandidateIds>
              </BallotSelection>
              <BallotSelection>
                <CandidateIds>can456</CandidateIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
          <CandidateCollection>
            <Candidate objectId="can123">
              <BallotName>
                <Text language="en">Jerry Seinfeld</Text>
              </BallotName>
            </Candidate>
            <Candidate objectId="can456">
              <BallotName>
                <Text language="en">Larry David</Text>
              </BallotName>
            </Candidate>
          </CandidateCollection>
        </Election>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(candidate_election)

    self.validator.check()

  def test_candidates_with_ballot_selections_options_get_flagged_warns(self):
    candidate_election = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest objectId="con987" xsi:type="CandidateContest">
              <BallotSelection>
                <CandidateIds>can123</CandidateIds>
              </BallotSelection>
              <BallotSelection>
                <CandidateIds>can456</CandidateIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
          <CandidateCollection>
            <Candidate objectId="can123">
              <BallotName>
                <Text language="en">Yes</Text>
              </BallotName>
            </Candidate>
            <Candidate objectId="can456">
              <BallotName>
                <Text language="en">No</Text>
              </BallotName>
            </Candidate>
          </CandidateCollection>
        </Election>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(candidate_election)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check()

    self.assertEqual(
        context.exception.log_entry[0].message,
        (
            "Candidates can123, can456 should be "
            "BallotMeasureSelection elements. Similarly, Contest "
            "con987 should be changed to a BallotMeasureContest "
            "instead of a CandidateContest."
        ),
    )

  def test_only_flagged_candidates_and_contests_are_reported_warns(self):
    election_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest objectId="con-fake-1" xsi:type="CandidateContest">
              <BallotSelection xsi:type="CandidateSelection">
                <CandidateIds>can-fake-1</CandidateIds>
              </BallotSelection>
              <BallotSelection xsi:type="CandidateSelection">
                <CandidateIds>can-fake-2</CandidateIds>
              </BallotSelection>
            </Contest>
            <Contest objectId="con-fake-2" xsi:type="CandidateContest">
              <BallotSelection xsi:type="CandidateSelection">
                <CandidateIds>can-fake-2</CandidateIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
          <CandidateCollection>
            <Candidate objectId="can-fake-1">
              <BallotName>
                <Text language="en">Yes</Text>
              </BallotName>
            </Candidate>
            <Candidate objectId="can-fake-2">
              <BallotName>
                <Text language="en">Jane Doe</Text>
              </BallotName>
            </Candidate>
          </CandidateCollection>
        </Election>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(election_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check()
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Candidates can-fake-1 should be BallotMeasureSelection elements."
        " Similarly, Contest con-fake-1 should be changed to a"
        " BallotMeasureContest instead of a CandidateContest.",
    )

  def test_election_rules_include_improper_candidate_contest(self):
    self.assertIn(
        election_rules.ImproperCandidateContest,
        election_rules.ELECTION_RULES,
    )


class WinnerCountLimitTest(absltest.TestCase):

  def setUp(self):
    super().setUp()
    self.validator = election_rules.WinnerCountLimit()

  def test_elements_returns_candidate_contest(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["CandidateContest"])

  def test_empty_candidate_ids_are_ignored_succeeds(self):
    election_string = """
      <ElectionReport>
        <Election>
          <CandidateCollection>
            <Candidate objectId="can-fake">
              <PostElectionStatus>winner</PostElectionStatus>
            </Candidate>
          </CandidateCollection>
          <ContestCollection>
            <Contest objectId="con-fake" type="CandidateContest">
              <BallotSelection objectId="bs-fake-1" type="CandidateSelection">
                <CandidateIds></CandidateIds>
              </BallotSelection>
              <BallotSelection objectId="bs-fake-2" type="CandidateSelection">
                <CandidateIds>can-fake</CandidateIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(election_string)
    self.validator.election_tree = election_tree
    self.validator.setup()

    self.validator.check(election_tree.find(".//Contest"))

  def test_winner_count_equals_number_elected_succeeds(self):
    election_string = """
      <ElectionReport>
        <Election>
          <CandidateCollection>
            <Candidate objectId="can1">
              <PostElectionStatus>winner</PostElectionStatus>
            </Candidate>
            <Candidate objectId="can2">
              <PostElectionStatus>projected-winner</PostElectionStatus>
            </Candidate>
          </CandidateCollection>
          <ContestCollection>
            <Contest objectId="cc1" type="CandidateContest">
              <NumberElected>2</NumberElected>
              <BallotSelection objectId="bs1" type="CandidateSelection">
                <CandidateIds>can1</CandidateIds>
              </BallotSelection>
              <BallotSelection objectId="bs2" type="CandidateSelection">
                <CandidateIds>can2</CandidateIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(election_string)
    self.validator.election_tree = election_tree
    self.validator.setup()

    self.validator.check(election_tree.find(".//Contest"))

  def test_winner_count_exceeds_number_elected_fails(self):
    election_string = """
      <ElectionReport>
        <Election>
          <CandidateCollection>
            <Candidate objectId="can1">
              <PostElectionStatus>winner</PostElectionStatus>
            </Candidate>
            <Candidate objectId="can2">
              <PostElectionStatus>projected-winner</PostElectionStatus>
            </Candidate>
          </CandidateCollection>
          <ContestCollection>
            <Contest objectId="cc1" type="CandidateContest">
              <NumberElected>1</NumberElected>
              <BallotSelection objectId="bs1" type="CandidateSelection">
                <CandidateIds>can1</CandidateIds>
              </BallotSelection>
              <BallotSelection objectId="bs2" type="CandidateSelection">
                <CandidateIds>can2</CandidateIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(election_string)
    self.validator.election_tree = election_tree
    self.validator.setup()

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree.find(".//Contest"))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Contest cc1 has 2 candidates with PostElectionStatus of 'winner' or"
        " 'projected-winner', which exceeds NumberElected: 1.",
    )

  def test_number_elected_is_missing_succeeds(self):
    election_string = """
      <ElectionReport>
        <Election>
          <CandidateCollection>
            <Candidate objectId="can1">
              <PostElectionStatus>winner</PostElectionStatus>
            </Candidate>
          </CandidateCollection>
          <ContestCollection>
            <Contest objectId="cc1" type="CandidateContest">
              <BallotSelection objectId="bs1" type="CandidateSelection">
                <CandidateIds>can1</CandidateIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(election_string)
    self.validator.election_tree = election_tree
    self.validator.setup()

    self.validator.check(election_tree.find(".//Contest"))

  def test_number_elected_is_missing_and_winner_count_exceeds_default_fails(
      self,
  ):
    election_string = """
      <ElectionReport>
        <Election>
          <CandidateCollection>
            <Candidate objectId="can1">
              <PostElectionStatus>winner</PostElectionStatus>
            </Candidate>
            <Candidate objectId="can2">
              <PostElectionStatus>projected-winner</PostElectionStatus>
            </Candidate>
          </CandidateCollection>
          <ContestCollection>
            <Contest objectId="cc1" type="CandidateContest">
              <BallotSelection objectId="bs1" type="CandidateSelection">
                <CandidateIds>can1</CandidateIds>
              </BallotSelection>
              <BallotSelection objectId="bs2" type="CandidateSelection">
                <CandidateIds>can2</CandidateIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(election_string)
    self.validator.election_tree = election_tree
    self.validator.setup()

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree.find(".//Contest"))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Contest cc1 has 2 candidates with PostElectionStatus of 'winner' or"
        " 'projected-winner', which exceeds NumberElected: 1.",
    )

  def test_number_elected_is_not_an_integer_uses_default_fails(self):
    election_string = """
      <ElectionReport>
        <Election>
          <CandidateCollection>
            <Candidate objectId="can1">
              <PostElectionStatus>winner</PostElectionStatus>
            </Candidate>
            <Candidate objectId="can2">
              <PostElectionStatus>winner</PostElectionStatus>
            </Candidate>
          </CandidateCollection>
          <ContestCollection>
            <Contest objectId="cc1" type="CandidateContest">
              <BallotSelection objectId="bs1" type="CandidateSelection">
                <CandidateIds>can1</CandidateIds>
              </BallotSelection>
              <BallotSelection objectId="bs2" type="CandidateSelection">
                <CandidateIds>can2</CandidateIds>
              </BallotSelection>
              <NumberElected>two</NumberElected>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(election_string)
    self.validator.election_tree = election_tree
    self.validator.setup()

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree.find(".//Contest"))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Contest cc1 has 2 candidates with PostElectionStatus of 'winner' or"
        " 'projected-winner', which exceeds NumberElected: 1.",
    )

  def test_non_winner_statuses_succeeds(self):
    election_string = """
      <ElectionReport>
        <Election>
          <CandidateCollection>
            <Candidate objectId="can1">
              <PostElectionStatus>advanced-to-runoff</PostElectionStatus>
            </Candidate>
            <Candidate objectId="can2">
              <PostElectionStatus>withdrawn</PostElectionStatus>
            </Candidate>
            <Candidate objectId="can3">
              <PostElectionStatus>winner</PostElectionStatus>
            </Candidate>
          </CandidateCollection>
          <ContestCollection>
            <Contest objectId="cc1" type="CandidateContest">
              <NumberElected>1</NumberElected>
              <BallotSelection objectId="bs1" type="CandidateSelection">
                <CandidateIds>can1</CandidateIds>
              </BallotSelection>
              <BallotSelection objectId="bs2" type="CandidateSelection">
                <CandidateIds>can2</CandidateIds>
              </BallotSelection>
              <BallotSelection objectId="bs3" type="CandidateSelection">
                <CandidateIds>can3</CandidateIds>
              </BallotSelection>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(election_string)
    self.validator.election_tree = election_tree
    self.validator.setup()

    self.validator.check(election_tree.find(".//Contest"))

  def test_election_rules_include_winner_count_limit(self):
    self.assertIn(
        election_rules.WinnerCountLimit,
        election_rules.ELECTION_RULES,
    )


class SubsequentContestIdIsValidRelatedContestTest(absltest.TestCase):

  def setUp(self):
    super().setUp()
    self.validator = election_rules.SubsequentContestIdIsValidRelatedContest()

  def test_elements_returns_election_report(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["ElectionReport"])

  def test_contests_without_any_end_dates_do_not_compare_end_dates(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="con-fake-1">
              <SubsequentContestId>con-fake-2</SubsequentContestId>
            </Contest>
            <Contest objectId="con-fake-2"/>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    self.validator.check(election_tree)

  def test_election_without_end_date_does_not_reuse_previous_contest_end_date(
      self,
  ):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="con-fake-1">
              <SubsequentContestId>con-fake-3</SubsequentContestId>
              <EndDate>2020-11-03</EndDate>
            </Contest>
            <Contest objectId="con-fake-2">
              <EndDate>2020-10-01</EndDate>
            </Contest>
          </ContestCollection>
          <EndDate>2020-11-03</EndDate>
        </Election>
        <Election>
          <ContestCollection>
            <Contest objectId="con-fake-3"/>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    self.validator.check(election_tree)

  def test_valid_subsequent_contest_succeeds(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_123">
              <SubsequentContestId>cc_456</SubsequentContestId>
              <OfficeIds>office1</OfficeIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
            </Contest>
          </ContestCollection>
          <EndDate>2020-03-03</EndDate>
        </Election>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_456">
              <OfficeIds>office1</OfficeIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
            </Contest>
          </ContestCollection>
          <EndDate>2020-11-03</EndDate>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    self.validator.check(election_tree)

  def test_subsequent_contest_with_mismatched_office_ids_fails(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_123">
              <SubsequentContestId>cc_456</SubsequentContestId>
              <OfficeIds>office1</OfficeIds>
            </Contest>
            <Contest objectId="cc_456">
              <OfficeIds>office2</OfficeIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree)
    self.assertLen(context.exception.log_entry, 1)
    self.assertIn(
        "Contest cc_123 references a subsequent contest with a different "
        "office id",
        context.exception.log_entry[0].message,
    )

  def test_subsequent_contest_with_mismatched_primary_party_ids_fails(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_123">
              <SubsequentContestId>cc_456</SubsequentContestId>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
            </Contest>
            <Contest objectId="cc_456">
              <PrimaryPartyIds>party2</PrimaryPartyIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree)
    self.assertLen(context.exception.log_entry, 1)
    self.assertIn(
        "Contest cc_123 references a subsequent contest with different primary "
        "party ids",
        context.exception.log_entry[0].message,
    )

  def test_subsequent_contest_with_no_primary_party_ids_succeeds(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_123">
              <SubsequentContestId>cc_456</SubsequentContestId>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
            </Contest>
            <Contest objectId="cc_456"/>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    self.validator.check(election_tree)

  def test_subsequent_contest_with_earlier_end_date_from_election_fails(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_001"/>
          </ContestCollection>
          <EndDate>2020-02-03</EndDate>
        </Election>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_123">
              <SubsequentContestId>cc_001</SubsequentContestId>
            </Contest>
          </ContestCollection>
          <EndDate>2020-03-03</EndDate>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree)
    self.assertLen(context.exception.log_entry, 1)
    self.assertIn(
        "Contest cc_123 references a subsequent contest with an earlier end "
        "date.",
        context.exception.log_entry[0].message,
    )

  def test_subsequent_contest_with_earlier_end_date_from_contest_fails(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_123">
              <SubsequentContestId>cc_002</SubsequentContestId>
            </Contest>
          </ContestCollection>
          <EndDate>2020-03-03</EndDate>
        </Election>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_002">
              <EndDate>2020-02-03</EndDate>
            </Contest>
          </ContestCollection>
          <EndDate>2020-11-03</EndDate>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree)
    self.assertLen(context.exception.log_entry, 1)
    self.assertIn(
        "Contest cc_123 references a subsequent contest with an earlier end "
        "date.",
        context.exception.log_entry[0].message,
    )

  def test_subsequent_contest_contains_original_in_composing_contest_ids_fails(
      self,
  ):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_123">
              <SubsequentContestId>cc_456</SubsequentContestId>
            </Contest>
            <Contest objectId="cc_456">
              <ComposingContestIds>cc_123</ComposingContestIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree)
    self.assertLen(context.exception.log_entry, 1)
    self.assertIn(
        "Contest cc_123 is listed as a composing contest for its subsequent "
        "contest. Two contests can be linked by SubsequentContestId or "
        "ComposingContestId, but not both.",
        context.exception.log_entry[0].message,
    )

  def test_subsequent_contest_does_not_exist_fails(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_123">
              <SubsequentContestId>cc_missing</SubsequentContestId>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree)
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Could not find SubsequentContest cc_missing referenced by Contest"
        " cc_123.",
    )

  def test_subsequent_contest_with_same_end_date_succeeds(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="con-fake-1">
              <SubsequentContestId>con-fake-2</SubsequentContestId>
              <OfficeIds>off-fake</OfficeIds>
            </Contest>
            <Contest objectId="con-fake-2">
              <OfficeIds>off-fake</OfficeIds>
            </Contest>
          </ContestCollection>
          <StartDate>2020-03-03</StartDate>
          <EndDate>2020-03-03</EndDate>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    self.validator.check(election_tree)

  def test_contests_without_office_ids_succeeds(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="con-fake-1">
              <SubsequentContestId>con-fake-2</SubsequentContestId>
            </Contest>
            <Contest objectId="con-fake-2"/>
          </ContestCollection>
          <StartDate>2020-03-03</StartDate>
          <EndDate>2020-03-03</EndDate>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    self.validator.check(election_tree)

  def test_whitespace_office_ids_are_treated_as_missing_succeeds(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="con-fake-1">
              <SubsequentContestId>con-fake-2</SubsequentContestId>
              <OfficeIds>  </OfficeIds>
            </Contest>
            <Contest objectId="con-fake-2">
              <OfficeIds>   </OfficeIds>
            </Contest>
          </ContestCollection>
          <StartDate>2020-03-03</StartDate>
          <EndDate>2020-03-03</EndDate>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    self.validator.check(election_tree)

  def test_only_subsequent_contest_has_primary_party_ids_fails(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="con-fake-1">
              <SubsequentContestId>con-fake-2</SubsequentContestId>
              <OfficeIds>off-fake</OfficeIds>
            </Contest>
            <Contest objectId="con-fake-2">
              <OfficeIds>off-fake</OfficeIds>
              <PrimaryPartyIds>par-fake</PrimaryPartyIds>
            </Contest>
          </ContestCollection>
          <StartDate>2020-03-03</StartDate>
          <EndDate>2020-03-03</EndDate>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree)
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Contest con-fake-1 references a subsequent contest with different"
        " primary party ids.",
    )

  def test_subsequent_contest_without_end_date_uses_election_end_date_succeeds(
      self,
  ):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="con-fake-1">
              <SubsequentContestId>con-fake-3</SubsequentContestId>
              <OfficeIds>off-fake</OfficeIds>
              <EndDate>2020-01-20</EndDate>
            </Contest>
            <Contest objectId="con-fake-2">
              <OfficeIds>off-fake</OfficeIds>
              <EndDate>2020-01-10</EndDate>
            </Contest>
            <Contest objectId="con-fake-3">
              <OfficeIds>off-fake</OfficeIds>
            </Contest>
          </ContestCollection>
          <StartDate>2020-01-01</StartDate>
          <EndDate>2020-01-31</EndDate>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    self.validator.check(election_tree)

  def test_election_rules_include_subsequent_contest_id_is_valid(self):
    self.assertIn(
        election_rules.SubsequentContestIdIsValidRelatedContest,
        election_rules.ELECTION_RULES,
    )


class ComposingContestIdsTest(absltest.TestCase):

  def setUp(self):
    super().setUp()
    self.validator = election_rules.ComposingContestIdsAreValidRelatedContests()

  def test_elements_returns_election_report(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["ElectionReport"])

  def test_valid_composing_contests_succeeds(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_456">
              <OfficeIds>office1</OfficeIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
            </Contest>
            <Contest objectId="cc_789">
              <OfficeIds>office1</OfficeIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
            </Contest>
            <Contest objectId="cc_123">
              <ComposingContestIds>cc_456 cc_789</ComposingContestIds>
              <OfficeIds>office1</OfficeIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    election_tree = etree.fromstring(root_string)

    self.validator.check(election_tree)

  def test_composing_contest_appears_multiple_times_fails(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_456"/>
            <Contest objectId="cc_789">
              <ComposingContestIds>cc_456</ComposingContestIds>
            </Contest>
            <Contest objectId="cc_123">
              <ComposingContestIds>cc_456</ComposingContestIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree)
    self.assertIn(
        "Contest cc_456 is listed as a ComposingContest for more than one "
        "parent contest.  ComposingContests should be a strict hierarchy",
        context.exception.log_entry[0].message,
    )

  def test_composing_contest_with_mismatched_office_ids_fails(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_456">
              <OfficeIds>office2</OfficeIds>
            </Contest>
            <Contest objectId="cc_123">
              <ComposingContestIds>cc_456</ComposingContestIds>
              <OfficeIds>office1</OfficeIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree)
    self.assertIn(
        "Contest cc_123 and composing contest cc_456 have different office ids",
        context.exception.log_entry[0].message,
    )

  def test_composing_contest_with_mismatched_primary_party_ids_fails(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_456">
              <PrimaryPartyIds>party2</PrimaryPartyIds>
            </Contest>
            <Contest objectId="cc_123">
              <ComposingContestIds>cc_456</ComposingContestIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree)
    self.assertIn(
        "Contest cc_123 and composing contest cc_456 have different primary "
        "party ids",
        context.exception.log_entry[0].message,
    )

  def test_composing_contests_reference_each_other_fails(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_456">
              <ComposingContestIds>cc_123</ComposingContestIds>
            </Contest>
            <Contest objectId="cc_123">
              <ComposingContestIds>cc_456</ComposingContestIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree)
    self.assertIn(
        "Contest cc_456 and contest cc_123 reference each other as composing "
        "contests",
        context.exception.log_entry[0].message,
    )

  def test_composing_contest_does_not_exist_fails(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="cc_123">
              <ComposingContestIds>cc_missing</ComposingContestIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(election_tree)
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Could not find ComposingContest cc_missing referenced by Contest"
        " cc_123.",
    )

  def test_composing_contests_without_office_ids_succeeds(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="con-fake-parent">
              <ComposingContestIds>con-fake-child</ComposingContestIds>
            </Contest>
            <Contest objectId="con-fake-child"/>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    self.validator.check(election_tree)

  def test_whitespace_office_ids_are_treated_as_missing_succeeds(self):
    root_string = """
      <ElectionReport>
        <Election>
          <ContestCollection>
            <Contest objectId="con-fake-parent">
              <ComposingContestIds>con-fake-child</ComposingContestIds>
              <OfficeIds>  </OfficeIds>
            </Contest>
            <Contest objectId="con-fake-child">
              <OfficeIds>   </OfficeIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(root_string)

    self.validator.check(election_tree)

  def test_election_rules_include_composing_contest_ids_are_valid(self):
    self.assertIn(
        election_rules.ComposingContestIdsAreValidRelatedContests,
        election_rules.ELECTION_RULES,
    )


class ContestContainsValidStartDateTest(absltest.TestCase):

  def setUp(self):
    super(ContestContainsValidStartDateTest, self).setUp()
    self.validator = election_rules.ContestContainsValidStartDate(
        schema_tree=_SUBTYPE_SCHEMA_TREE
    )
    self.today_date = datetime.datetime.now(datetime.timezone.utc)

  def test_elements_includes_subtypes(self):
    elements = self.validator.elements()

    self.assertCountEqual(
        elements,
        [
            "Contest",
            "BallotMeasureContest",
            "CandidateContest",
            "PartyContest",
            "RetentionContest",
        ],
    )

  def test_contest_with_no_start_date_succeeds(self):
    contest_string = """
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
      </Contest>
      """

    self.validator.check(etree.fromstring(contest_string))
    self.assertEmpty(self.validator.error_log)
    self.assertIsNone(self.validator.end_date)
    self.assertIsNone(self.validator.start_date)

  def test_contest_with_start_date_in_the_past_warns(self):
    yesterday_date = self.today_date - datetime.timedelta(days=1)
    start_date = yesterday_date.strftime("%Y-%m-%d")
    contest_string = f"""
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
        <StartDate>{start_date}</StartDate>
      </Contest>
      """

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        f"The date {start_date} is in the past.",
    )

  def test_contest_with_start_date_in_the_future_succeeds(self):
    tomorrow_date = self.today_date + datetime.timedelta(days=1)
    start_date = tomorrow_date.strftime("%Y-%m-%d")
    contest_string = f"""
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
        <StartDate>{start_date}</StartDate>
      </Contest>
      """

    self.validator.check(etree.fromstring(contest_string))
    self.assertEmpty(self.validator.error_log)

  def test_contest_with_bad_formatted_start_date_fails(self):
    contest_string = """
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
        <StartDate>blah</StartDate>
      </Contest>
      """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "The StartDate text should be of the formats: yyyy-mm-dd, or yyyy, or"
        " yyyy-mm",
    )

  @freezegun.freeze_time("2022-01-01")
  def test_validator_reused_after_past_start_date_succeeds(self):
    past_contest_string = """
      <Contest objectId="con-fake-1" type="CandidateContest">
        <StartDate>2021-01-01</StartDate>
      </Contest>
      """
    contest_without_dates_string = """
      <Contest objectId="con-fake-2" type="CandidateContest"/>
      """
    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(etree.fromstring(past_contest_string))

    self.validator.check(etree.fromstring(contest_without_dates_string))

    self.assertEmpty(self.validator.error_log)
    self.assertIsNone(self.validator.start_date)

  def test_election_rules_include_contest_contains_valid_start_date(self):
    self.assertIn(
        election_rules.ContestContainsValidStartDate,
        election_rules.ELECTION_RULES,
    )


class ContestContainsValidEndDateTest(absltest.TestCase):

  def setUp(self):
    super(ContestContainsValidEndDateTest, self).setUp()
    self.validator = election_rules.ContestContainsValidEndDate(
        schema_tree=_SUBTYPE_SCHEMA_TREE
    )
    self.today_date = datetime.datetime.now(datetime.timezone.utc)

  def test_elements_includes_subtypes(self):
    elements = self.validator.elements()

    self.assertCountEqual(
        elements,
        [
            "Contest",
            "BallotMeasureContest",
            "CandidateContest",
            "PartyContest",
            "RetentionContest",
        ],
    )

  def test_contest_with_no_end_date_succeeds(self):
    contest_string = """
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
      </Contest>
      """

    self.validator.check(etree.fromstring(contest_string))
    self.assertEmpty(self.validator.error_log)
    self.assertIsNone(self.validator.end_date)
    self.assertIsNone(self.validator.start_date)

  def test_contest_with_end_date_in_the_past_warns(self):
    yesterday_date = self.today_date - datetime.timedelta(days=1)
    end_date = yesterday_date.strftime("%Y-%m-%d")
    contest_string = f"""
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
        <EndDate>{end_date}</EndDate>
      </Contest>
      """

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        f"The date {end_date} is in the past.",
    )

  def test_contest_with_end_date_in_the_future_succeeds(self):
    tomorrow_date = self.today_date + datetime.timedelta(days=1)
    end_date = tomorrow_date.strftime("%Y-%m-%d")
    contest_string = f"""
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
        <EndDate>{end_date}</EndDate>
      </Contest>
      """

    self.validator.check(etree.fromstring(contest_string))
    self.assertEmpty(self.validator.error_log)

  def test_contest_with_bad_formatted_end_date_fails(self):
    contest_string = """
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
        <EndDate>blah</EndDate>
      </Contest>
      """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "The EndDate text should be of the formats: yyyy-mm-dd, or yyyy, or"
        " yyyy-mm",
    )

  @freezegun.freeze_time("2022-01-01")
  def test_validator_reused_after_past_end_date_succeeds(self):
    past_contest_string = """
      <Contest objectId="con-fake-1" type="CandidateContest">
        <EndDate>2021-01-01</EndDate>
      </Contest>
      """
    contest_without_dates_string = """
      <Contest objectId="con-fake-2" type="CandidateContest"/>
      """
    with self.assertRaises(loggers.ElectionWarning):
      self.validator.check(etree.fromstring(past_contest_string))

    self.validator.check(etree.fromstring(contest_without_dates_string))

    self.assertEmpty(self.validator.error_log)
    self.assertIsNone(self.validator.end_date)

  def test_election_rules_include_contest_contains_valid_end_date(self):
    self.assertIn(
        election_rules.ContestContainsValidEndDate,
        election_rules.ELECTION_RULES,
    )


class ContestEndDateOccursAfterStartDateTest(absltest.TestCase):

  def setUp(self):
    super(ContestEndDateOccursAfterStartDateTest, self).setUp()
    self.validator = election_rules.ContestEndDateOccursAfterStartDate(
        schema_tree=_SUBTYPE_SCHEMA_TREE
    )
    self.today_date = datetime.datetime.now(datetime.timezone.utc)

  def test_elements_includes_subtypes(self):
    elements = self.validator.elements()

    self.assertCountEqual(
        elements,
        [
            "Contest",
            "BallotMeasureContest",
            "CandidateContest",
            "PartyContest",
            "RetentionContest",
        ],
    )

  def test_contest_with_no_dates_succeeds(self):
    contest_string = """
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
      </Contest>
      """

    self.validator.check(etree.fromstring(contest_string))
    self.assertEmpty(self.validator.error_log)
    self.assertIsNone(self.validator.end_date)
    self.assertIsNone(self.validator.start_date)

  def test_contest_with_end_date_before_start_date_fails(self):
    yesterday_date = self.today_date - datetime.timedelta(days=1)
    start_date = self.today_date.strftime("%Y-%m-%d")
    end_date = yesterday_date.strftime("%Y-%m-%d")
    contest_string = f"""
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
        <StartDate>{start_date}</StartDate>
        <EndDate>{end_date}</EndDate>
      </Contest>
      """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        f"""The dates (start: {start_date}, end: {end_date}) are invalid.
      The end date must be the same or after the start date.""",
    )

  def test_contest_with_same_start_and_end_date_succeeds(self):
    start_date = self.today_date.strftime("%Y-%m-%d")
    end_date = self.today_date.strftime("%Y-%m-%d")
    contest_string = f"""
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
        <StartDate>{start_date}</StartDate>
        <EndDate>{end_date}</EndDate>
      </Contest>
      """

    self.validator.check(etree.fromstring(contest_string))
    self.assertEmpty(self.validator.error_log)

  def test_contest_with_end_date_after_start_date_succeeds(self):
    tomorrow_date = self.today_date + datetime.timedelta(days=1)
    start_date = self.today_date.strftime("%Y-%m-%d")
    end_date = tomorrow_date.strftime("%Y-%m-%d")
    contest_string = f"""
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
        <StartDate>{start_date}</StartDate>
        <EndDate>{end_date}</EndDate>
      </Contest>
      """

    self.validator.check(etree.fromstring(contest_string))
    self.assertEmpty(self.validator.error_log)

  def test_validator_reused_after_end_date_before_start_date_succeeds(self):
    invalid_contest_string = """
      <Contest objectId="con-fake-1" type="CandidateContest">
        <StartDate>2023-01-02</StartDate>
        <EndDate>2023-01-01</EndDate>
      </Contest>
      """
    valid_contest_string = """
      <Contest objectId="con-fake-2" type="CandidateContest">
        <StartDate>2023-01-01</StartDate>
        <EndDate>2023-01-02</EndDate>
      </Contest>
      """
    with self.assertRaises(loggers.ElectionError):
      self.validator.check(etree.fromstring(invalid_contest_string))

    self.validator.check(etree.fromstring(valid_contest_string))

    self.assertEmpty(self.validator.error_log)

  def test_election_rules_include_contest_end_date_after_start_date(self):
    self.assertIn(
        election_rules.ContestEndDateOccursAfterStartDate,
        election_rules.ELECTION_RULES,
    )


class ContestEndDateOccursBeforeSubsequentContestStartDateTest(
    absltest.TestCase
):

  def setUp(self):
    super(
        ContestEndDateOccursBeforeSubsequentContestStartDateTest, self
    ).setUp()
    self.validator = (
        election_rules.ContestEndDateOccursBeforeSubsequentContestStartDate()
    )

  def test_elements_returns_election_report(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["ElectionReport"])

  def test_contest_with_no_subsequent_contest_succeeds(self):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest objectId="con1" xsi:type="CandidateContest">
              <OfficeIds>office1</OfficeIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
              <StartDate>2023-05-19</StartDate>
              <EndDate>2023-05-19</EndDate>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    self.validator.check(etree.fromstring(election_report_string))
    self.assertEmpty(self.validator.error_log)

  def test_contest_with_non_existent_subsequent_contest_succeeds(self):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest objectId="con1" xsi:type="CandidateContest">
              <OfficeIds>office1</OfficeIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
              <SubsequentContestId>FakeContest</SubsequentContestId>
              <StartDate>2023-05-19</StartDate>
              <EndDate>2023-05-19</EndDate>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    self.validator.check(etree.fromstring(election_report_string))
    self.assertEmpty(self.validator.error_log)

  def test_subsequent_contest_with_no_dates_succeeds(self):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest objectId="con1" xsi:type="CandidateContest">
              <OfficeIds>office1</OfficeIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
              <SubsequentContestId>con2</SubsequentContestId>
              <StartDate>2023-05-19</StartDate>
              <EndDate>2023-05-19</EndDate>
            </Contest>
            <Contest objectId="con2" xsi:type="CandidateContest">
              <OfficeIds>office2</OfficeIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    self.validator.check(etree.fromstring(election_report_string))
    self.assertEmpty(self.validator.error_log)

  def test_contest_with_end_date_same_as_subsequent_contest_start_date_succeeds(
      self,
  ):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest objectId="con1" xsi:type="CandidateContest">
              <OfficeIds>office1</OfficeIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
              <SubsequentContestId>con2</SubsequentContestId>
              <StartDate>2023-05-19</StartDate>
              <EndDate>2023-05-19</EndDate>
            </Contest>
            <Contest objectId="con2" xsi:type="CandidateContest">
              <OfficeIds>office2</OfficeIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
              <StartDate>2023-05-19</StartDate>
              <EndDate>2023-05-19</EndDate>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    self.validator.check(etree.fromstring(election_report_string))
    self.assertEmpty(self.validator.error_log)

  def test_contest_with_end_date_before_subsequent_contest_start_date_succeeds(
      self,
  ):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest objectId="con1" xsi:type="CandidateContest">
              <OfficeIds>office1</OfficeIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
              <SubsequentContestId>con2</SubsequentContestId>
              <StartDate>2023-05-19</StartDate>
              <EndDate>2023-05-19</EndDate>
            </Contest>
            <Contest objectId="con2" xsi:type="CandidateContest">
              <OfficeIds>office2</OfficeIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
              <StartDate>2023-05-20</StartDate>
              <EndDate>2023-05-20</EndDate>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    self.validator.check(etree.fromstring(election_report_string))
    self.assertEmpty(self.validator.error_log)

  def test_contest_with_end_date_after_subsequent_contest_start_date_fails(
      self,
  ):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest objectId="con1" xsi:type="CandidateContest">
              <OfficeIds>office1</OfficeIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
              <SubsequentContestId>con2</SubsequentContestId>
              <StartDate>2023-05-20</StartDate>
              <EndDate>2023-05-20</EndDate>
            </Contest>
            <Contest objectId="con2" xsi:type="CandidateContest">
              <OfficeIds>office2</OfficeIds>
              <PrimaryPartyIds>party1</PrimaryPartyIds>
              <StartDate>2023-05-19</StartDate>
              <EndDate>2023-05-19</EndDate>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(election_report_string))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Contest con1 with end date 2023-05-20 does not occur before subsequent"
        " contest con2 with start date 2023-05-19",
    )

  def test_subsequent_contest_without_dates_listed_after_contest_succeeds(
      self,
  ):
    election_report_string = """
      <ElectionReport  xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest objectId="con-fake-1" xsi:type="CandidateContest">
              <SubsequentContestId>con-fake-2</SubsequentContestId>
              <StartDate>2023-05-10</StartDate>
              <EndDate>2023-05-20</EndDate>
            </Contest>
            <Contest objectId="con-fake-2" xsi:type="CandidateContest"/>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """

    self.validator.check(etree.fromstring(election_report_string))

    self.assertEmpty(self.validator.error_log)

  def test_election_rules_include_end_date_before_subsequent_start_date(self):
    self.assertIn(
        election_rules.ContestEndDateOccursBeforeSubsequentContestStartDate,
        election_rules.ELECTION_RULES,
    )


class ContestStartDateContainsCorrespondingEndDateTest(absltest.TestCase):

  def setUp(self):
    super(ContestStartDateContainsCorrespondingEndDateTest, self).setUp()
    self.validator = (
        election_rules.ContestStartDateContainsCorrespondingEndDate(
            schema_tree=_SUBTYPE_SCHEMA_TREE
        )
    )

  def test_elements_includes_subtypes(self):
    elements = self.validator.elements()

    self.assertCountEqual(
        elements,
        [
            "Contest",
            "BallotMeasureContest",
            "CandidateContest",
            "PartyContest",
            "RetentionContest",
        ],
    )

  def test_contest_with_no_dates_succeeds(self):
    contest_string = """
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
      </Contest>
      """

    self.validator.check(etree.fromstring(contest_string))
    self.assertEmpty(self.validator.error_log)

  def test_contest_with_only_start_date_fails(self):
    contest_string = """
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
        <StartDate>2023-05-26</StartDate>
      </Contest>
      """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Contest has a StartDate but is missing an EndDate. Every StartDate"
        " must have a corresponding EndDate.",
    )

  def test_contest_with_only_end_date_fails(self):
    contest_string = """
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
        <EndDate>2023-05-26</EndDate>
      </Contest>
      """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Contest has an EndDate but is missing a StartDate. Every EndDate"
        " must have a corresponding StartDate.",
    )

  def test_contest_with_start_and_end_date_succeeds(self):
    contest_string = """
      <Contest objectId="con1" type="CandidateContest">
        <OfficeIds>office1</OfficeIds>
        <PrimaryPartyIds>party1</PrimaryPartyIds>
        <StartDate>2023-05-26</StartDate>
        <EndDate>2023-05-26</EndDate>
      </Contest>
      """

    self.validator.check(etree.fromstring(contest_string))
    self.assertEmpty(self.validator.error_log)

  def test_election_rules_include_contest_start_date_contains_end_date(self):
    self.assertIn(
        election_rules.ContestStartDateContainsCorrespondingEndDate,
        election_rules.ELECTION_RULES,
    )


class CandidateContestTypesAreCompatibleTest(absltest.TestCase):

  def setUp(self):
    super(CandidateContestTypesAreCompatibleTest, self).setUp()
    self.validator = election_rules.CandidateContestTypesAreCompatible()

  def test_elements_returns_candidate_contest(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["CandidateContest"])

  def test_contest_with_general_and_primary_types_fails(self):
    election_report_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <Name>Fake Contest</Name>
              <Type>GENERAL</Type>
              <Type>PRIMARY</Type>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    contest_element = etree.fromstring(election_report_string).find(
        ".//ContestCollection/Contest"
    )

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(contest_element)
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "CandidateContest contest-1 has incompatible type values. A contest"
        " cannot have both a general and primary type.",
    )

  def test_contest_with_general_and_partisan_primary_open_types_fails(self):
    election_report_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <Name>Fake Contest</Name>
              <Type>GENERAL</Type>
              <Type>PARTISAN-PRIMARY-OPEN</Type>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    contest_element = etree.fromstring(election_report_string).find(
        ".//ContestCollection/Contest"
    )

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(contest_element)
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "CandidateContest contest-1 has incompatible type values. A contest"
        " cannot have both a general and primary type.",
    )

  def test_contest_with_general_and_partisan_primary_closed_types_fails(self):
    election_report_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <Name>Fake Contest</Name>
              <Type>GENERAL</Type>
              <Type>PARTISAN-PRIMARY-CLOSED</Type>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    contest_element = etree.fromstring(election_report_string).find(
        ".//ContestCollection/Contest"
    )

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(contest_element)
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "CandidateContest contest-1 has incompatible type values. A contest"
        " cannot have both a general and primary type.",
    )

  def test_contest_with_compatible_types_succeeds(self):
    election_report_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election objectId="election-1">
          <ContestCollection>
            <Contest objectId="contest-1" xsi:type="CandidateContest">
              <Name>Fake Contest</Name>
              <Type>GENERAL</Type>
              <Type>RUNOFF</Type>
              <Type>SPECIAL</Type>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    contest_element = etree.fromstring(election_report_string).find(
        ".//ContestCollection/Contest"
    )

    self.validator.check(contest_element)

  def test_election_rules_include_candidate_contest_types_are_compatible(self):
    self.assertIn(
        election_rules.CandidateContestTypesAreCompatible,
        election_rules.ELECTION_RULES,
    )


class ValidatePollsCloseDatetimesTest(absltest.TestCase):

  def setUp(self):
    super(ValidatePollsCloseDatetimesTest, self).setUp()
    self.validator = election_rules.ValidatePollsCloseDatetimes(
        schema_tree=_SUBTYPE_SCHEMA_TREE
    )

  def test_elements_includes_subtypes(self):
    elements = self.validator.elements()

    self.assertCountEqual(
        elements,
        [
            "Contest",
            "BallotMeasureContest",
            "CandidateContest",
            "PartyContest",
            "RetentionContest",
        ],
    )

  def test_latest_after_earliest_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <EarliestPollsClose>2023-11-07T18:00:00Z</EarliestPollsClose>
        <LatestPollsClose>2023-11-07T20:00:00Z</LatestPollsClose>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_latest_equals_earliest_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <EarliestPollsClose>2023-11-07T18:00:00Z</EarliestPollsClose>
        <LatestPollsClose>2023-11-07T18:00:00Z</LatestPollsClose>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_latest_before_earliest_fails(self):
    contest_string = """
      <Contest objectId="con1">
        <EarliestPollsClose>2023-11-07T20:00:00Z</EarliestPollsClose>
        <LatestPollsClose>2023-11-07T18:00:00Z</LatestPollsClose>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "LatestPollsClose (2023-11-07T18:00:00Z) must not be before"
        " EarliestPollsClose (2023-11-07T20:00:00Z) for Contest con1.",
    )

  def test_missing_latest_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <EarliestPollsClose>2023-11-07T18:00:00Z</EarliestPollsClose>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_missing_earliest_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <LatestPollsClose>2023-11-07T20:00:00Z</LatestPollsClose>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_invalid_earliest_datetime_fails(self):
    contest_string = """
      <Contest objectId="con1">
        <EarliestPollsClose>invalid-date</EarliestPollsClose>
        <LatestPollsClose>2023-11-07T20:00:00Z</LatestPollsClose>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Invalid PollsClose datetime format in Contest con1: Invalid isoformat"
        " string: 'invalid-date'",
    )

  def test_invalid_latest_datetime_fails(self):
    contest_string = """
      <Contest objectId="con1">
        <EarliestPollsClose>2023-11-07T18:00:00Z</EarliestPollsClose>
        <LatestPollsClose>invalid-date</LatestPollsClose>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Invalid PollsClose datetime format in Contest con1: Invalid isoformat"
        " string: 'invalid-date'",
    )

  def test_valid_datetimes_with_no_timezone_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <EarliestPollsClose>2023-11-07T18:00:00</EarliestPollsClose>
        <LatestPollsClose>2023-11-07T20:00:00</LatestPollsClose>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_valid_datetimes_with_timezone_offset_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <EarliestPollsClose>2023-11-07T18:00:00-05:00</EarliestPollsClose>
        <LatestPollsClose>2023-11-07T20:00:00-05:00</LatestPollsClose>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_valid_datetimes_with_space_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <EarliestPollsClose> 2023-11-07T18:00:00Z </EarliestPollsClose>
        <LatestPollsClose> 2023-11-07T20:00:00Z </LatestPollsClose>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_election_rules_include_validate_polls_close_datetimes(self):
    self.assertIn(
        election_rules.ValidatePollsCloseDatetimes,
        election_rules.ELECTION_RULES,
    )


class ValidateResultsExpectedTest(absltest.TestCase):

  def setUp(self):
    super(ValidateResultsExpectedTest, self).setUp()
    self.validator = election_rules.ValidateResultsExpected(
        schema_tree=_SUBTYPE_SCHEMA_TREE
    )

  def test_elements_includes_subtypes(self):
    elements = self.validator.elements()

    self.assertCountEqual(
        elements,
        [
            "Contest",
            "BallotMeasureContest",
            "CandidateContest",
            "PartyContest",
            "RetentionContest",
        ],
    )

  def test_missing_results_expected_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>preliminary</StageType>
            <ExpectedStartDateTime>2023-11-07T20:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_missing_stage_collection_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsExpected>2023-11-07T22:00:00Z</ResultsExpected>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_missing_stage_expected_start_date_time_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsExpected>2023-11-07T22:00:00Z</ResultsExpected>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>preliminary</StageType>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_invalid_datetime_fails(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsExpected>invalid-date</ResultsExpected>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Invalid ResultsExpected datetime format in Contest con1: Invalid"
        " isoformat string: 'invalid-date'",
    )

  def test_only_no_results_stages_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsExpected>2023-11-07T18:00:00Z</ResultsExpected>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>no-results</StageType>
            <ExpectedStartDateTime>2023-11-07T20:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_results_expected_after_earliest_stage_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsExpected>2023-11-07T22:00:00Z</ResultsExpected>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>no-results</StageType>
            <ExpectedStartDateTime>2023-11-07T18:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
          <ResultsReportingStage>
            <StageType>preliminary</StageType>
            <ExpectedStartDateTime>2023-11-07T20:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
          <ResultsReportingStage>
            <StageType>official</StageType>
            <ExpectedStartDateTime>2023-11-15T10:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_results_expected_equals_earliest_stage_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsExpected>2023-11-07T20:00:00Z</ResultsExpected>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>no-results</StageType>
            <ExpectedStartDateTime>2023-11-07T18:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
          <ResultsReportingStage>
            <StageType>preliminary</StageType>
            <ExpectedStartDateTime>2023-11-07T20:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
          <ResultsReportingStage>
            <StageType>official</StageType>
            <ExpectedStartDateTime>2023-11-15T10:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_results_expected_before_earliest_stage_fails(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsExpected>2023-11-07T19:00:00Z</ResultsExpected>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>no-results</StageType>
            <ExpectedStartDateTime>2023-11-07T18:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
          <ResultsReportingStage>
            <StageType>preliminary</StageType>
            <ExpectedStartDateTime>2023-11-07T20:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
          <ResultsReportingStage>
            <StageType>official</StageType>
            <ExpectedStartDateTime>2023-11-15T10:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "ResultsExpected (2023-11-07T19:00:00Z) must not be before the"
        " ExpectedStartDateTime (2023-11-07T20:00:00Z) of the earliest"
        " ResultsReportingStage for Contest con1.",
    )

  def test_equal_earliest_stage_times_report_first_stage_text_fails(self):
    contest_string = """
      <Contest objectId="con-fake">
        <ResultsExpected>2023-11-07T19:00:00Z</ResultsExpected>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>preliminary</StageType>
            <ExpectedStartDateTime>2023-11-07T20:00:00+00:00</ExpectedStartDateTime>
          </ResultsReportingStage>
          <ResultsReportingStage>
            <StageType>official</StageType>
            <ExpectedStartDateTime>2023-11-07T15:00:00-05:00</ExpectedStartDateTime>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "ResultsExpected (2023-11-07T19:00:00Z) must not be before the"
        " ExpectedStartDateTime (2023-11-07T20:00:00+00:00) of the earliest"
        " ResultsReportingStage for Contest con-fake.",
    )

  def test_invalid_stage_datetime_fails(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsExpected>2023-11-07T20:00:00Z</ResultsExpected>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>preliminary</StageType>
            <ExpectedStartDateTime>invalid-date</ExpectedStartDateTime>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Invalid ExpectedStartDateTime datetime format for the"
        " 'preliminary' ResultsReportingStage in Contest con1:"
        " Invalid isoformat string: 'invalid-date'",
    )

  def test_election_rules_include_validate_results_expected(self):
    self.assertIn(
        election_rules.ValidateResultsExpected,
        election_rules.ELECTION_RULES,
    )


class ValidateResultsEmbargoEndTest(absltest.TestCase):

  def setUp(self):
    super(ValidateResultsEmbargoEndTest, self).setUp()
    self.validator = election_rules.ValidateResultsEmbargoEnd(
        schema_tree=_SUBTYPE_SCHEMA_TREE
    )

  def test_elements_includes_subtypes(self):
    elements = self.validator.elements()

    self.assertCountEqual(
        elements,
        [
            "Contest",
            "BallotMeasureContest",
            "CandidateContest",
            "PartyContest",
            "RetentionContest",
        ],
    )

  def test_missing_results_embargo_end_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>official</StageType>
            <ExpectedStartDateTime>2023-11-07T20:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_missing_stage_collection_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsEmbargoEnd>2023-11-07T22:00:00Z</ResultsEmbargoEnd>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_missing_official_stage_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsEmbargoEnd>2023-11-07T22:00:00Z</ResultsEmbargoEnd>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>preliminary</StageType>
            <ExpectedStartDateTime>2023-11-07T20:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_missing_official_stage_expected_start_date_time_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsEmbargoEnd>2023-11-07T22:00:00Z</ResultsEmbargoEnd>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>official</StageType>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_invalid_datetime_fails(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsEmbargoEnd>invalid-date</ResultsEmbargoEnd>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Invalid ResultsEmbargoEnd datetime format in Contest con1: Invalid"
        " isoformat string: 'invalid-date'",
    )

  def test_results_embargo_end_before_official_stage_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsEmbargoEnd>2023-11-07T18:00:00Z</ResultsEmbargoEnd>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>official</StageType>
            <ExpectedStartDateTime>2023-11-07T20:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_results_embargo_end_equals_official_stage_succeeds(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsEmbargoEnd>2023-11-07T20:00:00Z</ResultsEmbargoEnd>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>official</StageType>
            <ExpectedStartDateTime>2023-11-07T20:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_results_embargo_end_after_official_stage_fails(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsEmbargoEnd>2023-11-07T21:00:00Z</ResultsEmbargoEnd>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>official</StageType>
            <ExpectedStartDateTime>2023-11-07T20:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "ResultsEmbargoEnd (2023-11-07T21:00:00Z) must not be after the"
        " ExpectedStartDateTime (2023-11-07T20:00:00Z) of the official"
        " ResultsReportingStage for Contest con1.",
    )

  def test_invalid_official_stage_datetime_fails(self):
    contest_string = """
      <Contest objectId="con1">
        <ResultsEmbargoEnd>2023-11-07T21:00:00Z</ResultsEmbargoEnd>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>official</StageType>
            <ExpectedStartDateTime>invalid-date</ExpectedStartDateTime>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Invalid ExpectedStartDateTime datetime format for the 'official'"
        " ResultsReportingStage in Contest con1: Invalid isoformat string: "
        "'invalid-date'",
    )

  def test_first_official_stage_is_used_when_duplicated_succeeds(self):
    contest_string = """
      <Contest objectId="con-fake">
        <ResultsEmbargoEnd>2023-11-07T09:00:00Z</ResultsEmbargoEnd>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <StageType>official</StageType>
            <ExpectedStartDateTime>2023-11-07T10:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
          <ResultsReportingStage>
            <StageType>official</StageType>
            <ExpectedStartDateTime>2023-11-07T08:00:00Z</ExpectedStartDateTime>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest_string))

  def test_election_rules_include_validate_results_embargo_end(self):
    self.assertIn(
        election_rules.ValidateResultsEmbargoEnd,
        election_rules.ELECTION_RULES,
    )


class ResultsReportingStagesMustHaveUniqueTypeTest(absltest.TestCase):

  def setUp(self):
    super(ResultsReportingStagesMustHaveUniqueTypeTest, self).setUp()
    self.validator = election_rules.ResultsReportingStagesMustHaveUniqueType()

  def test_elements_returns_results_reporting_stage_collection(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["ResultsReportingStageCollection"])

  def test_empty_collection_succeeds(self):
    collection_string = """
      <ResultsReportingStageCollection>
      </ResultsReportingStageCollection>
    """

    self.validator.check(etree.fromstring(collection_string))

  def test_unique_stage_types_succeeds(self):
    collection_string = """
      <ResultsReportingStageCollection>
        <ResultsReportingStage>
          <StageType>preliminary</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>official</StageType>
        </ResultsReportingStage>
      </ResultsReportingStageCollection>
    """

    self.validator.check(etree.fromstring(collection_string))

  def test_duplicate_stage_types_fails(self):
    collection_string = """
      <ResultsReportingStageCollection>
        <ResultsReportingStage>
          <StageType>preliminary</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>preliminary</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>preliminary</StageType>
        </ResultsReportingStage>
      </ResultsReportingStageCollection>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(collection_string))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Duplicate ResultsReportingStage StageType 'preliminary' found in the"
        " same ResultsReportingStageCollection.",
    )
    self.assertLen(context.exception.log_entry[0].elements, 3)

  def test_multiple_duplicate_stage_types_fails(self):
    collection_string = """
      <ResultsReportingStageCollection>
        <ResultsReportingStage>
          <StageType>preliminary</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>preliminary</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>preliminary</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>official</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>official</StageType>
        </ResultsReportingStage>
      </ResultsReportingStageCollection>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(collection_string))
    self.assertLen(context.exception.log_entry, 2)

  def test_missing_stage_type_succeeds(self):
    collection_string = """
      <ResultsReportingStageCollection>
        <ResultsReportingStage>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>preliminary</StageType>
        </ResultsReportingStage>
      </ResultsReportingStageCollection>
    """

    self.validator.check(etree.fromstring(collection_string))

  def test_empty_stage_type_succeeds(self):
    collection_string = """
      <ResultsReportingStageCollection>
        <ResultsReportingStage>
          <StageType> </StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>preliminary</StageType>
        </ResultsReportingStage>
      </ResultsReportingStageCollection>
    """

    self.validator.check(etree.fromstring(collection_string))

  def test_election_rules_include_reporting_stages_must_have_unique_type(self):
    self.assertIn(
        election_rules.ResultsReportingStagesMustHaveUniqueType,
        election_rules.ELECTION_RULES,
    )


class ValidateResultReportingStagesTest(parameterized.TestCase):
  _EMPTY_STAGES_ERROR = (
      "ResultsReportingStageCollection must contain at least one"
      " ResultsReportingStage element when InheritFromComposedContest is"
      " not true."
  )
  _MISSING_REQUIRED_STAGES_WARNING = (
      "ResultsReportingStageCollection should contain at least two"
      " ResultsReportingStage elements, including one of StageType"
      " 'no-results' and at least one of StageType 'preliminary' or"
      " 'official', when InheritFromComposedContest is not true."
  )

  def setUp(self):
    super().setUp()
    self.validator = election_rules.ValidateResultReportingStages()

  def test_elements_returns_results_reporting_stage_collection(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["ResultsReportingStageCollection"])

  def test_registered_in_election_rules(self):
    self.assertIn(
        election_rules.ValidateResultReportingStages, rules.ELECTION_RULES
    )

  def _setup_election_with_composed_contest(self, collection_string):
    election_string = f"""
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest objectId="c-parent" xsi:type="CandidateContest">
              <ComposingContestIds>c-child</ComposingContestIds>
            </Contest>
            <Contest objectId="c-child" xsi:type="CandidateContest">
              {collection_string}
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(election_string)
    self.validator.election_tree = election_tree
    self.validator.setup()
    return election_tree.find(".//ResultsReportingStageCollection")

  @parameterized.parameters("true", "1")
  def test_inherit_true_without_stages_succeeds(self, inherit):
    collection_element = self._setup_election_with_composed_contest(f"""
        <ResultsReportingStageCollection>
          <InheritFromComposedContest>{inherit}</InheritFromComposedContest>
        </ResultsReportingStageCollection>
    """)

    self.validator.check(collection_element)

  @parameterized.parameters("true", "1")
  def test_inherit_true_with_stages_fails(self, inherit):
    collection_element = self._setup_election_with_composed_contest(f"""
        <ResultsReportingStageCollection>
          <InheritFromComposedContest>{inherit}</InheritFromComposedContest>
          <ResultsReportingStage>
            <StageType>preliminary</StageType>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
    """)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(collection_element)

    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "ResultsReportingStageCollection must not contain any"
        " ResultsReportingStage elements when InheritFromComposedContest is"
        " true.",
    )
    self.assertEqual(
        context.exception.log_entry[0].elements, [collection_element]
    )

  def test_inherit_true_not_composing_contest_fails(self):
    election_string = """
      <ElectionReport xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <Election>
          <ContestCollection>
            <Contest objectId="c-orphan" xsi:type="CandidateContest">
              <ResultsReportingStageCollection>
                <InheritFromComposedContest>true</InheritFromComposedContest>
              </ResultsReportingStageCollection>
            </Contest>
          </ContestCollection>
        </Election>
      </ElectionReport>
    """
    election_tree = etree.fromstring(election_string)
    self.validator.election_tree = election_tree
    self.validator.setup()
    collection_element = election_tree.find(
        ".//ResultsReportingStageCollection"
    )

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(collection_element)

    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Contest c-orphan sets InheritFromComposedContest to true but is not"
        " listed in the ComposingContestIds of any other Contest.",
    )
    self.assertEqual(
        context.exception.log_entry[0].elements,
        [collection_element.getparent()],
    )

  @parameterized.parameters(
      ("false", "preliminary"),
      ("false", "official"),
      ("0", "preliminary"),
      ("0", "official"),
  )
  def test_inherit_false_with_stages_succeeds(self, inherit, result_stage):
    collection_string = f"""
      <ResultsReportingStageCollection>
        <InheritFromComposedContest>{inherit}</InheritFromComposedContest>
        <ResultsReportingStage>
          <StageType>no-results</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>{result_stage}</StageType>
        </ResultsReportingStage>
      </ResultsReportingStageCollection>
    """
    collection_element = etree.fromstring(collection_string)

    self.validator.check(collection_element)

  @parameterized.parameters("false", "0")
  def test_inherit_false_without_stages_fails(self, inherit):
    collection_string = f"""
      <ResultsReportingStageCollection>
        <InheritFromComposedContest>{inherit}</InheritFromComposedContest>
      </ResultsReportingStageCollection>
    """
    collection_element = etree.fromstring(collection_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(collection_element)

    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        self._EMPTY_STAGES_ERROR,
    )
    self.assertEqual(
        context.exception.log_entry[0].elements, [collection_element]
    )

  @parameterized.parameters("preliminary", "official")
  def test_inherit_omitted_with_stages_succeeds(self, result_stage):
    collection_string = f"""
      <ResultsReportingStageCollection>
        <ResultsReportingStage>
          <StageType>no-results</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>{result_stage}</StageType>
        </ResultsReportingStage>
      </ResultsReportingStageCollection>
    """
    collection_element = etree.fromstring(collection_string)

    self.validator.check(collection_element)

  def test_multiple_stages_including_intermediate_stage_succeeds(self):
    collection_string = """
      <ResultsReportingStageCollection>
        <ResultsReportingStage>
          <StageType>no-results</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>exit-polls</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>preliminary</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>official</StageType>
        </ResultsReportingStage>
      </ResultsReportingStageCollection>
    """
    collection_element = etree.fromstring(collection_string)

    self.validator.check(collection_element)

  def test_inherit_omitted_without_stages_fails(self):
    collection_string = """
      <ResultsReportingStageCollection>
      </ResultsReportingStageCollection>
    """
    collection_element = etree.fromstring(collection_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(collection_element)

    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        self._EMPTY_STAGES_ERROR,
    )
    self.assertEqual(
        context.exception.log_entry[0].elements, [collection_element]
    )

  def test_inherit_empty_without_stages_fails(self):
    collection_string = """
      <ResultsReportingStageCollection>
        <InheritFromComposedContest> </InheritFromComposedContest>
      </ResultsReportingStageCollection>
    """
    collection_element = etree.fromstring(collection_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(collection_element)

    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        self._EMPTY_STAGES_ERROR,
    )
    self.assertEqual(
        context.exception.log_entry[0].elements, [collection_element]
    )

  @parameterized.parameters("no-results", "preliminary", "official")
  def test_single_stage_warns(self, stage_type):
    collection_string = f"""
      <ResultsReportingStageCollection>
        <ResultsReportingStage>
          <StageType>{stage_type}</StageType>
        </ResultsReportingStage>
      </ResultsReportingStageCollection>
    """
    collection_element = etree.fromstring(collection_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(collection_element)

    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        self._MISSING_REQUIRED_STAGES_WARNING,
    )
    self.assertEqual(
        context.exception.log_entry[0].elements, [collection_element]
    )

  def test_missing_no_results_stage_warns(self):
    collection_string = """
      <ResultsReportingStageCollection>
        <ResultsReportingStage>
          <StageType>preliminary</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>official</StageType>
        </ResultsReportingStage>
      </ResultsReportingStageCollection>
    """
    collection_element = etree.fromstring(collection_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(collection_element)

    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        self._MISSING_REQUIRED_STAGES_WARNING,
    )
    self.assertEqual(
        context.exception.log_entry[0].elements, [collection_element]
    )

  def test_missing_preliminary_and_official_stage_warns(self):
    collection_string = """
      <ResultsReportingStageCollection>
        <ResultsReportingStage>
          <StageType>no-results</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>exit-polls</StageType>
        </ResultsReportingStage>
      </ResultsReportingStageCollection>
    """
    collection_element = etree.fromstring(collection_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(collection_element)

    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        self._MISSING_REQUIRED_STAGES_WARNING,
    )
    self.assertEqual(
        context.exception.log_entry[0].elements, [collection_element]
    )

  def test_stage_with_empty_stage_type_warns(self):
    collection_string = """
      <ResultsReportingStageCollection>
        <ResultsReportingStage>
          <StageType>no-results</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType> </StageType>
        </ResultsReportingStage>
      </ResultsReportingStageCollection>
    """
    collection_element = etree.fromstring(collection_string)

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(collection_element)

    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        self._MISSING_REQUIRED_STAGES_WARNING,
    )
    self.assertEqual(
        context.exception.log_entry[0].elements, [collection_element]
    )

  def test_stage_with_missing_stage_type_text_is_ignored_succeeds(self):
    collection_string = """
      <ResultsReportingStageCollection>
        <ResultsReportingStage>
          <StageType>no-results</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType>preliminary</StageType>
        </ResultsReportingStage>
        <ResultsReportingStage>
          <StageType></StageType>
        </ResultsReportingStage>
      </ResultsReportingStageCollection>
    """
    collection_element = etree.fromstring(collection_string)

    self.validator.check(collection_element)


class NotEmptyUniqueDataSourceUrisTest(absltest.TestCase):

  def setUp(self):
    super(NotEmptyUniqueDataSourceUrisTest, self).setUp()
    self.validator = election_rules.NotEmptyUniqueDataSourceUris()

  def test_elements_returns_data_source_collection(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["DataSourceCollection"])

  def test_valid_unique_uris_succeeds(self):
    xml_string = """
      <DataSourceCollection>
        <DataSource objectId="ds1">
          <Uri language="en">http://source1.com</Uri>
          <Uri language="es">http://source1.com</Uri>
        </DataSource>
        <DataSource objectId="ds2">
          <Uri language="en">http://source2.com</Uri>
        </DataSource>
      </DataSourceCollection>
    """

    self.validator.check(etree.fromstring(xml_string))

  def test_duplicate_uris_across_data_sources_fails(self):
    xml_string = """
      <DataSourceCollection>
        <DataSource objectId="ds1">
          <Uri language="en">http://duplicate.com</Uri>
        </DataSource>
        <DataSource objectId="ds2">
          <Uri language="en">http://duplicate.com</Uri>
        </DataSource>
      </DataSourceCollection>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(xml_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "DataSource entities ds1, ds2 have duplicate Uri"
        " 'http://duplicate.com'.",
    )

  def test_empty_uri_fails(self):
    xml_string = """
      <DataSourceCollection>
        <DataSource objectId="ds1">
          <Uri language="en">   </Uri>
        </DataSource>
      </DataSourceCollection>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(xml_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "DataSource ds1 has an empty Uri.",
    )

  def test_multiple_empty_uris_are_not_reported_as_duplicates_fails(self):
    xml_string = """
      <DataSourceCollection>
        <DataSource objectId="ds-fake-1">
          <Uri language="en">   </Uri>
        </DataSource>
        <DataSource objectId="ds-fake-2">
          <Uri language="en"></Uri>
        </DataSource>
      </DataSourceCollection>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(xml_string))
    messages = [entry.message for entry in context.exception.log_entry]
    self.assertEqual(
        messages,
        [
            "DataSource ds-fake-1 has an empty Uri.",
            "DataSource ds-fake-2 has an empty Uri.",
        ],
    )

  def test_election_rules_include_not_empty_unique_data_source_uris(self):
    self.assertIn(
        election_rules.NotEmptyUniqueDataSourceUris,
        election_rules.ELECTION_RULES,
    )


class UniqueDataSourceDisplayNamesTest(absltest.TestCase):

  def setUp(self):
    super(UniqueDataSourceDisplayNamesTest, self).setUp()
    self.validator = election_rules.UniqueDataSourceDisplayNames()

  def test_elements_returns_data_source_collection(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["DataSourceCollection"])

  def test_valid_unique_display_names_succeeds(self):
    xml_string = """
      <DataSourceCollection>
        <DataSource objectId="ds1">
          <DisplayName>
            <Text language="en">Source 1</Text>
            <Text language="es">Origen 1</Text>
          </DisplayName>
        </DataSource>
        <DataSource objectId="ds2">
          <DisplayName>
            <Text language="en">Source 2</Text>
          </DisplayName>
        </DataSource>
      </DataSourceCollection>
    """

    self.validator.check(etree.fromstring(xml_string))

  def test_duplicate_display_names_across_data_sources_fails(self):
    xml_string = """
      <DataSourceCollection>
        <DataSource objectId="ds1">
          <DisplayName><Text language="en">Duplicate Name</Text></DisplayName>
        </DataSource>
        <DataSource objectId="ds2">
          <DisplayName><Text language="es">Duplicate Name</Text></DisplayName>
        </DataSource>
      </DataSourceCollection>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(xml_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "DataSource entities ds1, ds2 have duplicate DisplayName"
        " 'Duplicate Name'.",
    )

  def test_display_name_without_text_fails(self):
    xml_string = """
      <DataSourceCollection>
        <DataSource objectId="ds1">
          <DisplayName><Text language="en">   </Text></DisplayName>
        </DataSource>
      </DataSourceCollection>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(xml_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "DataSource ds1 has a DisplayName element without text.",
    )

  def test_multiple_display_names_without_text_are_not_duplicates_fails(self):
    xml_string = """
      <DataSourceCollection>
        <DataSource objectId="ds-fake-1">
          <DisplayName><Text language="en">   </Text></DisplayName>
        </DataSource>
        <DataSource objectId="ds-fake-2">
          <DisplayName><Text language="en"></Text></DisplayName>
        </DataSource>
      </DataSourceCollection>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(xml_string))
    messages = [entry.message for entry in context.exception.log_entry]
    self.assertEqual(
        messages,
        [
            "DataSource ds-fake-1 has a DisplayName element without text.",
            "DataSource ds-fake-2 has a DisplayName element without text.",
        ],
    )

  def test_election_rules_include_unique_data_source_display_names(self):
    self.assertIn(
        election_rules.UniqueDataSourceDisplayNames,
        election_rules.ELECTION_RULES,
    )


class UniqueDataSourceLanguagesTest(absltest.TestCase):

  def setUp(self):
    super(UniqueDataSourceLanguagesTest, self).setUp()
    self.validator = election_rules.UniqueDataSourceLanguages()

  def test_elements_returns_data_source(self):
    self.assertEqual(self.validator.elements(), ["DataSource"])

  def test_valid_languages_succeeds(self):
    xml_string = """
      <DataSource objectId="ds1">
        <DisplayName>
          <Text language="en">Source 1</Text>
          <Text language="es">Origen 1</Text>
        </DisplayName>
        <Uri language="en">http://source1.com</Uri>
        <Uri language="es">http://source1.com</Uri>
      </DataSource>
    """

    self.validator.check(etree.fromstring(xml_string))

  def test_duplicate_uri_languages_within_same_data_source_fails(self):
    xml_string = """
      <DataSource objectId="ds1">
        <Uri language="en">http://source1.com</Uri>
        <Uri language="en">http://source2.com</Uri>
      </DataSource>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(xml_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "DataSource ds1 has multiple Uri elements with the same language 'en'.",
    )

  def test_uri_without_language_fails(self):
    xml_string = """
      <DataSource objectId="ds1">
        <Uri>http://source1.com</Uri>
      </DataSource>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(xml_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "DataSource ds1 has a Uri element without a language.",
    )

  def test_duplicate_uri_languages_with_surrounding_whitespace_fails(self):
    xml_string = """
      <DataSource objectId="ds-fake">
        <Uri language="en">http://www.fake.com/one</Uri>
        <Uri language=" en ">http://www.fake.com/two</Uri>
      </DataSource>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(xml_string))
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(
        context.exception.log_entry[0].message,
        "DataSource ds-fake has multiple Uri elements with the same language"
        " 'en'.",
    )

  def test_duplicate_uri_languages_reports_duplicate_uri(self):
    xml_string = """
      <DataSource objectId="ds-fake">
        <Uri language="en">http://www.fake.com/one</Uri>
        <Uri language="en">http://www.fake.com/two</Uri>
      </DataSource>
    """
    element = etree.fromstring(xml_string)
    duplicate_uri = element.findall("Uri")[1]

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(element)
    self.assertLen(context.exception.log_entry, 1)
    self.assertEqual(context.exception.log_entry[0].elements, [duplicate_uri])

  def test_election_rules_include_unique_data_source_languages(self):
    self.assertIn(
        election_rules.UniqueDataSourceLanguages,
        election_rules.ELECTION_RULES,
    )


class LimitAttributionRecursionTest(absltest.TestCase):

  def setUp(self):
    super(LimitAttributionRecursionTest, self).setUp()
    self.validator = election_rules.AttributionDepthLimit()

  def test_elements_returns_results_reporting_stage(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["ResultsReportingStage"])

  def test_nesting_depth_one_succeeds(self):
    xml_string = """
      <ResultsReportingStage>
        <StageType>preliminary</StageType>
        <Description><Text language="en">Stage</Text></Description>
        <ExpectedStartDateTime>2023-11-07T20:00:00Z</ExpectedStartDateTime>
        <Attribution>
          <DataSourceId>ds1</DataSourceId>
        </Attribution>
      </ResultsReportingStage>
    """

    self.validator.check(etree.fromstring(xml_string))

  def test_nesting_depth_three_succeeds(self):
    xml_string = """
      <ResultsReportingStage>
        <StageType>preliminary</StageType>
        <Description><Text language="en">Stage</Text></Description>
        <ExpectedStartDateTime>2023-11-07T20:00:00Z</ExpectedStartDateTime>
        <Attribution>
          <DataSourceId>ds1</DataSourceId>
          <Attribution>
            <DataSourceId>ds2</DataSourceId>
            <Attribution>
              <DataSourceId>ds3</DataSourceId>
            </Attribution>
          </Attribution>
        </Attribution>
      </ResultsReportingStage>
    """

    self.validator.check(etree.fromstring(xml_string))

  def test_nesting_depth_four_with_depth_limit_fails(self):
    xml_string = """
      <ResultsReportingStage>
        <StageType>preliminary</StageType>
        <Description><Text language="en">Stage</Text></Description>
        <ExpectedStartDateTime>2023-11-07T20:00:00Z</ExpectedStartDateTime>
        <Attribution>
          <DataSourceId>ds1</DataSourceId>
          <Attribution>
            <DataSourceId>ds2</DataSourceId>
            <Attribution>
              <DataSourceId>ds3</DataSourceId>
              <Attribution>
                <DataSourceId>ds4</DataSourceId>
              </Attribution>
            </Attribution>
          </Attribution>
        </Attribution>
      </ResultsReportingStage>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(xml_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Attribution starting with DataSourceId 'ds1' has a depth of 4,"
        " exceeding the limit of 3.",
    )

  def test_election_rules_include_attribution_depth_limit(self):
    self.assertIn(
        election_rules.AttributionDepthLimit,
        election_rules.ELECTION_RULES,
    )


class AttributionCyclesValidationTest(absltest.TestCase):

  def setUp(self):
    super().setUp()
    self.validator = election_rules.AttributionContainsNoCycles()

  def test_elements_returns_tree(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["tree"])

  def test_cycle_points_at_attributions_in_the_cycle(self):
    xml_string = """
      <ElectionReport>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <Attribution>
              <DataSourceId>ds-fake-1</DataSourceId>
              <Attribution>
                <DataSourceId>ds-fake-2</DataSourceId>
                <Attribution>
                  <DataSourceId>ds-fake-1</DataSourceId>
                </Attribution>
              </Attribution>
            </Attribution>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </ElectionReport>
    """
    tree = etree.fromstring(xml_string)
    self.validator.election_tree = tree

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check()

    attributions = tree.findall(".//Attribution")
    self.assertEqual(
        context.exception.log_entry[0].elements,
        [attributions[0], attributions[2], attributions[1]],
    )

  def test_attribution_graph_without_cycles_succeeds(self):
    xml_string = """
      <ElectionReport>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <Attribution>
              <DataSourceId>ds1</DataSourceId>
              <Attribution>
                <DataSourceId>ds2</DataSourceId>
              </Attribution>
            </Attribution>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(xml_string)

    self.validator.check()

  def test_direct_cycle_fails(self):
    xml_string = """
      <ElectionReport>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <Attribution>
              <DataSourceId>ds1</DataSourceId>
              <Attribution>
                <DataSourceId>ds1</DataSourceId>
              </Attribution>
            </Attribution>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(xml_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check()
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Cycle detected in Attribution: ds1 -> ds1",
    )

  def test_indirect_cycle_fails(self):
    xml_string = """
      <ElectionReport>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <Attribution>
              <DataSourceId>ds1</DataSourceId>
              <Attribution>
                <DataSourceId>ds2</DataSourceId>
                <Attribution>
                  <DataSourceId>ds1</DataSourceId>
                </Attribution>
              </Attribution>
            </Attribution>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(xml_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check()
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Cycle detected in Attribution: ds1 -> ds2 -> ds1",
    )

  def test_cycle_across_multiple_attributions_fails(self):
    xml_string = """
      <ElectionReport>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <Attribution>
              <DataSourceId>ds1</DataSourceId>
              <Attribution>
                <DataSourceId>ds2</DataSourceId>
              </Attribution>
            </Attribution>
            <Attribution>
              <DataSourceId>ds2</DataSourceId>
              <Attribution>
                <DataSourceId>ds1</DataSourceId>
              </Attribution>
            </Attribution>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(xml_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check()
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Cycle detected in Attribution: ds1 -> ds2 -> ds1",
    )

  def test_three_node_cycle_fails(self):
    xml_string = """
      <ElectionReport>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <Attribution>
              <DataSourceId>ds1</DataSourceId>
              <Attribution>
                <DataSourceId>ds2</DataSourceId>
                <Attribution>
                  <DataSourceId>ds3</DataSourceId>
                  <Attribution>
                    <DataSourceId>ds1</DataSourceId>
                  </Attribution>
                </Attribution>
              </Attribution>
            </Attribution>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(xml_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check()
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Cycle detected in Attribution: ds1 -> ds2 -> ds3 -> ds1",
    )

  def test_multiple_cycles_with_shared_node_fails(self):
    xml_string = """
      <ElectionReport>
        <ResultsReportingStageCollection>
          <ResultsReportingStage>
            <Attribution>
              <DataSourceId>ds1</DataSourceId>
              <Attribution>
                <DataSourceId>ds2</DataSourceId>
                <Attribution>
                  <DataSourceId>ds1</DataSourceId>
                </Attribution>
              </Attribution>
              <Attribution>
                <DataSourceId>ds3</DataSourceId>
                <Attribution>
                  <DataSourceId>ds1</DataSourceId>
                </Attribution>
              </Attribution>
            </Attribution>
          </ResultsReportingStage>
        </ResultsReportingStageCollection>
      </ElectionReport>
    """
    self.validator.election_tree = etree.fromstring(xml_string)

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check()

    self.assertLen(context.exception.log_entry, 2)
    messages = {entry.message for entry in context.exception.log_entry}
    self.assertEqual(
        messages,
        {
            "Cycle detected in Attribution: ds1 -> ds2 -> ds1",
            "Cycle detected in Attribution: ds1 -> ds3 -> ds1",
        },
    )

  def test_election_rules_include_attribution_contains_no_cycles(self):
    self.assertIn(
        election_rules.AttributionContainsNoCycles,
        election_rules.ELECTION_RULES,
    )


class ValidateSpecialBallotSelectionCountedInTotalTest(parameterized.TestCase):

  def setUp(self):
    super(ValidateSpecialBallotSelectionCountedInTotalTest, self).setUp()
    self.validator = (
        election_rules.ValidateSpecialBallotSelectionCountedInTotal()
    )

  def test_elements_returns_special_ballot_selections(self):
    elements = self.validator.elements()

    self.assertCountEqual(
        elements,
        [
            "BlankBallotSelection",
            "NullBallotSelection",
            "NoneOfTheAboveBallotSelection",
            "AggregateBallotSelection",
        ],
    )

  @parameterized.parameters(
      ("BlankBallotSelection", "true"),
      ("BlankBallotSelection", "false"),
      ("NullBallotSelection", "true"),
      ("NullBallotSelection", "false"),
      ("NoneOfTheAboveBallotSelection", "true"),
      ("NoneOfTheAboveBallotSelection", "false"),
  )
  def test_special_ballot_selections_with_counted_in_total_succeeds(
      self,
      tag,
      counted_in_total,
  ):
    element_string = f"""
      <{tag}>
        <CountedInTotal>{counted_in_total}</CountedInTotal>
      </{tag}>
    """

    self.validator.check(etree.fromstring(element_string))

  @parameterized.parameters(
      "BlankBallotSelection",
      "NullBallotSelection",
      "NoneOfTheAboveBallotSelection",
  )
  def test_special_ballot_selections_missing_counted_in_total_fails(self, tag):
    element_string = f"<{tag}></{tag}>"

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(element_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        f"{tag} must have an explicit value for CountedInTotal.",
    )

  def test_aggregate_ballot_selection_without_counted_in_total_succeeds(self):
    element_string = "<AggregateBallotSelection></AggregateBallotSelection>"

    self.validator.check(etree.fromstring(element_string))

  @parameterized.parameters("true", "false")
  def test_aggregate_ballot_selection_with_counted_in_total_fails(
      self,
      counted_in_total,
  ):
    element_string = f"""
      <AggregateBallotSelection>
        <CountedInTotal>{counted_in_total}</CountedInTotal>
      </AggregateBallotSelection>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(element_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "AggregateBallotSelection must not have CountedInTotal set.",
    )

  def test_election_rules_include_special_selection_counted_in_total(self):
    self.assertIn(
        election_rules.ValidateSpecialBallotSelectionCountedInTotal,
        election_rules.ELECTION_RULES,
    )


class ValidateIncludeInAggregationBallotSelectionsTest(parameterized.TestCase):

  def setUp(self):
    super(ValidateIncludeInAggregationBallotSelectionsTest, self).setUp()
    self.validator = (
        election_rules.ValidateIncludeInAggregationBallotSelections()
    )

  def test_elements_returns_candidate_and_party_contests(self):
    elements = self.validator.elements()

    self.assertCountEqual(elements, ["CandidateContest", "PartyContest"])

  @parameterized.parameters(
      ("CandidateContest", "CandidateSelection"),
      ("PartyContest", "PartySelection"),
  )
  def test_no_included_in_aggregation_selections_succeeds(
      self, contest_type, selection_tag
  ):
    contest = f"""
      <Contest objectId="con0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:type="{contest_type}">
        <{selection_tag} objectId="sel0">
          <IncludedInAggregation>false</IncludedInAggregation>
        </{selection_tag}>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest))

  @parameterized.parameters(
      ("CandidateContest", "CandidateSelection"),
      ("PartyContest", "PartySelection"),
  )
  def test_missing_aggregate_ballot_selection_fails(
      self, contest_type, selection_tag
  ):
    contest = f"""
      <Contest objectId="con0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:type="{contest_type}">
        <{selection_tag} objectId="sel0">
          <IncludedInAggregation>true</IncludedInAggregation>
        </{selection_tag}>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "Contest con0 has selections marked as IncludedInAggregation but is"
        " missing AggregateBallotSelection.",
    )

  @parameterized.parameters(
      ("CandidateContest", "CandidateSelection"),
      ("PartyContest", "PartySelection"),
  )
  def test_missing_vote_counts_collection_in_aggregate_fails(
      self, contest_type, selection_tag
  ):
    contest = f"""
      <Contest objectId="con0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:type="{contest_type}">
        <AggregateBallotSelection>
          <Selection>
            <Text language="en">Aggregate</Text>
          </Selection>
        </AggregateBallotSelection>
        <{selection_tag} objectId="sel0">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <Count>10</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "In Contest con0, the sum of vote counts (10.0) for selections marked"
        " as IncludedInAggregation exceeds the vote count (0.0) for the"
        " AggregateBallotSelection for vote count type='total' (GpUnit: '').",
    )

  @parameterized.parameters(
      ("CandidateContest", "CandidateSelection"),
      ("PartyContest", "PartySelection"),
  )
  def test_missing_count_element_succeeds(self, contest_type, selection_tag):
    contest = f"""
      <Contest objectId="con0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:type="{contest_type}">
        <AggregateBallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <Count>10</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </AggregateBallotSelection>
        <{selection_tag} objectId="sel0">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
            </VoteCounts>
            <VoteCounts>
              <Type>total</Type>
              <Count>5</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest))

  @parameterized.parameters(
      ("CandidateContest", "CandidateSelection"),
      ("PartyContest", "PartySelection"),
  )
  def test_count_that_is_not_a_number_is_ignored_succeeds(
      self, contest_type, selection_tag
  ):
    contest = f"""
      <Contest objectId="con0" xsi:type="{contest_type}"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
        <AggregateBallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <Count>10</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </AggregateBallotSelection>
        <{selection_tag} objectId="sel0">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <Count>many</Count>
            </VoteCounts>
            <VoteCounts>
              <Type>total</Type>
              <Count>5</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest))

  @parameterized.parameters(
      ("CandidateContest", "CandidateSelection"),
      ("PartyContest", "PartySelection"),
  )
  def test_sum_equals_aggregate_count_succeeds(
      self, contest_type, selection_tag
  ):
    contest = f"""
      <Contest objectId="con0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:type="{contest_type}">
        <AggregateBallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <Count>100</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </AggregateBallotSelection>
        <{selection_tag} objectId="sel0">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <Count>60</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
        <{selection_tag} objectId="sel1">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <Count>40</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest))

  @parameterized.parameters(
      ("CandidateContest", "CandidateSelection"),
      ("PartyContest", "PartySelection"),
  )
  def test_sum_equals_aggregate_count_for_other_type_succeeds(
      self, contest_type, selection_tag
  ):
    contest = f"""
      <Contest objectId="con0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:type="{contest_type}">
        <AggregateBallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>other</Type>
              <OtherType>seats-won</OtherType>
              <Count>100</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </AggregateBallotSelection>
        <{selection_tag} objectId="sel0">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>other</Type>
              <OtherType>seats-won</OtherType>
              <Count>60</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
        <{selection_tag} objectId="sel1">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>other</Type>
              <OtherType>seats-won</OtherType>
              <Count>40</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest))

  @parameterized.parameters(
      ("CandidateContest", "CandidateSelection"),
      ("PartyContest", "PartySelection"),
  )
  def test_sum_less_than_aggregate_count_succeeds(
      self, contest_type, selection_tag
  ):
    contest = f"""
      <Contest objectId="con0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:type="{contest_type}">
        <AggregateBallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <Count>100</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </AggregateBallotSelection>
        <{selection_tag} objectId="sel0">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <Count>50</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
        <{selection_tag} objectId="sel1">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <Count>40</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest))

  @parameterized.parameters(
      ("CandidateContest", "CandidateSelection"),
      ("PartyContest", "PartySelection"),
  )
  def test_sum_less_than_aggregate_count_for_other_type_succeeds(
      self, contest_type, selection_tag
  ):
    contest = f"""
      <Contest objectId="con0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:type="{contest_type}">
        <AggregateBallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>other</Type>
              <OtherType>seats-won</OtherType>
              <Count>100</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </AggregateBallotSelection>
        <{selection_tag} objectId="sel0">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>other</Type>
              <OtherType>seats-won</OtherType>
              <Count>50</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
        <{selection_tag} objectId="sel1">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>other</Type>
              <OtherType>seats-won</OtherType>
              <Count>40</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest))

  @parameterized.parameters(
      ("CandidateContest", "CandidateSelection"),
      ("PartyContest", "PartySelection"),
  )
  def test_sum_exceeds_aggregate_count_fails(self, contest_type, selection_tag):
    contest = f"""
      <Contest objectId="con0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:type="{contest_type}">
        <AggregateBallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <Count>100</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </AggregateBallotSelection>
        <{selection_tag} objectId="sel0">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <Count>60</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
        <{selection_tag} objectId="sel1">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <Count>50</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "In Contest con0, the sum of vote counts (110.0) for selections marked"
        " as IncludedInAggregation exceeds the vote count (100.0) for the"
        " AggregateBallotSelection for vote count type='total' (GpUnit: '').",
    )

  @parameterized.parameters(
      ("CandidateContest", "CandidateSelection"),
      ("PartyContest", "PartySelection"),
  )
  def test_sum_exceeds_aggregate_count_with_other_type_fails(
      self, contest_type, selection_tag
  ):
    contest = f"""
      <Contest objectId="con0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:type="{contest_type}">
        <AggregateBallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>other</Type>
              <OtherType>total-percent</OtherType>
              <Count>100</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </AggregateBallotSelection>
        <{selection_tag} objectId="sel0">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>other</Type>
              <OtherType>total-percent</OtherType>
              <Count>60</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
        <{selection_tag} objectId="sel1">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>other</Type>
              <OtherType>total-percent</OtherType>
              <Count>50</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
      </Contest>
    """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(contest))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "In Contest con0, the sum of vote counts (110.0) for selections marked"
        " as IncludedInAggregation exceeds the vote count (100.0) for the"
        " AggregateBallotSelection for vote count type='total-percent' "
        "(GpUnit: '').",
    )

  @parameterized.parameters(
      ("CandidateContest", "CandidateSelection"),
      ("PartyContest", "PartySelection"),
  )
  def test_sum_equals_aggregate_count_with_breakdown_by_type_and_gp_unit_succeeds(
      self, contest_type, selection_tag
  ):
    contest = f"""
      <Contest objectId="con0" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:type="{contest_type}">
        <AggregateBallotSelection>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <GpUnitId>gp0</GpUnitId>
              <Count>100</Count>
            </VoteCounts>
            <VoteCounts>
              <Type>total</Type>
              <GpUnitId>gp1</GpUnitId>
              <Count>100</Count>
            </VoteCounts>
            <VoteCounts>
              <Type>early</Type>
              <GpUnitId>gp0</GpUnitId>
              <Count>100</Count>
            </VoteCounts>
            <VoteCounts>
              <Type>early</Type>
              <GpUnitId>gp1</GpUnitId>
              <Count>100</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </AggregateBallotSelection>
        <{selection_tag} objectId="sel0">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <GpUnitId>gp0</GpUnitId>
              <Count>90</Count>
            </VoteCounts>
            <VoteCounts>
              <Type>total</Type>
              <GpUnitId>gp1</GpUnitId>
              <Count>80</Count>
            </VoteCounts>
            <VoteCounts>
              <Type>early</Type>
              <GpUnitId>gp0</GpUnitId>
              <Count>70</Count>
            </VoteCounts>
            <VoteCounts>
              <Type>early</Type>
              <GpUnitId>gp1</GpUnitId>
              <Count>60</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
        <{selection_tag} objectId="sel1">
          <IncludedInAggregation>true</IncludedInAggregation>
          <VoteCountsCollection>
            <VoteCounts>
              <Type>total</Type>
              <GpUnitId>gp0</GpUnitId>
              <Count>10</Count>
            </VoteCounts>
            <VoteCounts>
              <Type>total</Type>
              <GpUnitId>gp1</GpUnitId>
              <Count>20</Count>
            </VoteCounts>
            <VoteCounts>
              <Type>early</Type>
              <GpUnitId>gp0</GpUnitId>
              <Count>30</Count>
            </VoteCounts>
            <VoteCounts>
              <Type>early</Type>
              <GpUnitId>gp1</GpUnitId>
              <Count>40</Count>
            </VoteCounts>
          </VoteCountsCollection>
        </{selection_tag}>
      </Contest>
    """

    self.validator.check(etree.fromstring(contest))

  def test_election_rules_include_validate_include_in_aggregation(self):
    self.assertIn(
        election_rules.ValidateIncludeInAggregationBallotSelections,
        election_rules.ELECTION_RULES,
    )


if __name__ == "__main__":
  absltest.main()
