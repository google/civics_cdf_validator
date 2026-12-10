# -*- coding: utf-8 -*-
"""Unit test for voter_information_rules.py."""

from absl.testing import absltest
from absl.testing import parameterized
from civics_cdf_validator import loggers
from civics_cdf_validator.rulesets import voter_information_rules
from lxml import etree


class ElectoralCommissionCollectionExistsTest(absltest.TestCase):

  def setUp(self):
    super(ElectoralCommissionCollectionExistsTest, self).setUp()
    self.validator = (
        voter_information_rules.ElectoralCommissionCollectionExists()
    )

  def test_elements_returns_election_report(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["ElectionReport"])

  def test_election_report_without_electoral_commission_collection_fails(self):
    election_report_string = """
      <ElectionReport></ElectionReport>
      """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(election_report_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "ElectoralCommissionCollection should exist.",
    )

  def test_election_report_with_electoral_commission_collection_succeeds(self):
    election_report_string = """
      <ElectionReport>
        <ElectoralCommissionCollection></ElectoralCommissionCollection>
      </ElectionReport>
      """

    self.validator.check(etree.fromstring(election_report_string))

  def test_voter_information_rules_include_commission_collection_exists(self):
    self.assertIn(
        voter_information_rules.ElectoralCommissionCollectionExists,
        voter_information_rules.VOTER_INFORMATION_RULES,
    )


class VoterInformationCollectionExistsTest(absltest.TestCase):

  def setUp(self):
    super(VoterInformationCollectionExistsTest, self).setUp()
    self.validator = voter_information_rules.VoterInformationCollectionExists()

  def test_elements_returns_election_report(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["ElectionReport"])

  def test_election_report_without_voter_information_collection_warns(self):
    election_report_string = """
      <ElectionReport></ElectionReport>
      """

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(etree.fromstring(election_report_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "VoterInformationCollection should exist.",
    )

  def test_election_report_with_voter_information_collection_succeeds(self):
    election_report_string = """
      <ElectionReport>
        <VoterInformationCollection></VoterInformationCollection>
      </ElectionReport>
      """

    self.validator.check(etree.fromstring(election_report_string))

  def test_voter_information_rules_include_information_collection_exists(self):
    self.assertIn(
        voter_information_rules.VoterInformationCollectionExists,
        voter_information_rules.VOTER_INFORMATION_RULES,
    )


class NoExtraElectionElementsTest(parameterized.TestCase):
  """Elections should not have inappropriate elements."""

  def setUp(self):
    super(NoExtraElectionElementsTest, self).setUp()
    self.validator = voter_information_rules.NoExtraElectionElements()

  def test_elements_returns_election(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["Election"])

  def test_election_without_extra_elements_succeeds(self):
    election_report_string = """<Election></Election>"""

    self.validator.check(etree.fromstring(election_report_string))

  @parameterized.named_parameters(
      ("ballot_style_collection", "BallotStyleCollection"),
      ("candidate_collection", "CandidateCollection"),
      ("contest_collection", "ContestCollection"),
      ("count_status", "CountStatus"),
  )
  def test_election_with_extra_element_fails(self, element_name):
    election_report_string = f"""
      <Election>
        <{element_name}></{element_name}>
      </Election>
      """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(election_report_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        f"{element_name} should not exist.",
    )

  def test_voter_information_rules_include_no_extra_election_elements(self):
    self.assertIn(
        voter_information_rules.NoExtraElectionElements,
        voter_information_rules.VOTER_INFORMATION_RULES,
    )


class WarnOnElementsNotRecommendedForElectionTest(absltest.TestCase):
  """Elections should warn on elements that are not recommended."""

  def setUp(self):
    super(WarnOnElementsNotRecommendedForElectionTest, self).setUp()
    self.validator = (
        voter_information_rules.WarnOnElementsNotRecommendedForElection()
    )

  def test_elements_returns_election(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["Election"])

  def test_election_without_contact_information_succeeds(self):
    election_report_string = """<Election></Election>"""

    self.validator.check(etree.fromstring(election_report_string))

  def test_election_with_contact_information_warns(self):
    election_report_string = """
      <Election>
        <ContactInformation></ContactInformation>
      </Election>
      """

    with self.assertRaises(loggers.ElectionWarning) as context:
      self.validator.check(etree.fromstring(election_report_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        "ContactInformation is not recommended for Election, prefer using an"
        " ElectionAdministration.",
    )

  def test_voter_information_rules_include_not_recommended_for_election(self):
    self.assertIn(
        voter_information_rules.WarnOnElementsNotRecommendedForElection,
        voter_information_rules.VOTER_INFORMATION_RULES,
    )


class NoExtraElectionReportCollectionsTest(parameterized.TestCase):
  """ElectionReports should not have inappropriate elements."""

  def setUp(self):
    super(NoExtraElectionReportCollectionsTest, self).setUp()
    self.validator = voter_information_rules.NoExtraElectionReportCollections()

  def test_elements_returns_election_report(self):
    elements = self.validator.elements()

    self.assertEqual(elements, ["ElectionReport"])

  def test_election_report_without_extra_elements_succeeds(self):
    election_report_string = """<ElectionReport></ElectionReport>"""

    self.validator.check(etree.fromstring(election_report_string))

  @parameterized.named_parameters(
      ("committee_collection", "CommitteeCollection"),
      ("government_body_collection", "GovernmentBodyCollection"),
      ("office_collection", "OfficeCollection"),
      ("office_holder_tenure_collection", "OfficeHolderTenureCollection"),
      ("party_collection", "PartyCollection"),
      ("person_collection", "PersonCollection"),
  )
  def test_election_report_with_extra_collection_fails(self, collection_name):
    election_report_string = f"""
      <ElectionReport>
        <{collection_name}></{collection_name}>
      </ElectionReport>
      """

    with self.assertRaises(loggers.ElectionError) as context:
      self.validator.check(etree.fromstring(election_report_string))
    self.assertEqual(
        context.exception.log_entry[0].message,
        f"{collection_name} should not exist.",
    )

  def test_voter_information_rules_include_no_extra_report_collections(self):
    self.assertIn(
        voter_information_rules.NoExtraElectionReportCollections,
        voter_information_rules.VOTER_INFORMATION_RULES,
    )


if __name__ == "__main__":
  absltest.main()
