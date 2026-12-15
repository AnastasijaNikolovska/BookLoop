from datetime import timedelta

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from accounts.models import University, User, StudentBlock
from catalog.models import Book, Listing
from orders.models import Order, OrderItem, Review
from orders.services import (
    place_order,
    confirm_order,
    complete_order,
    cancel_order,
    expire_pending_orders,
    create_review,
    get_seller_rating,
)


class OrderServiceTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.university = University.objects.create(
            name='Test University',
            email_domain='test.edu',
        )

        cls.buyer = User.objects.create_user(
            email='buyer@test.edu',
            password='TestPassword123!',
            university=cls.university,
            email_verified_at=timezone.now(),
        )

        cls.seller = User.objects.create_user(
            email='seller@test.edu',
            password='TestPassword123!',
            university=cls.university,
            email_verified_at=timezone.now(),
        )

        cls.other_seller = User.objects.create_user(
            email='other@test.edu',
            password='TestPassword123!',
            university=cls.university,
            email_verified_at=timezone.now(),
        )

        cls.book = Book.objects.create(
            title='Introduction to Computer Science',
        )

    def create_listing(self, seller=None, price='500.00'):
        return Listing.objects.create(
            book=self.book,
            seller=seller or self.seller,
            price=price,
            book_condition=Listing.Condition.GOOD,
            description='Test listing',
        )

    def create_order(self):
        listing = self.create_listing()
        order = place_order(self.buyer, [listing.pk])
        return order, listing

    # --------------------------------------------------
    # ORDER PLACEMENT
    # --------------------------------------------------

    def test_successful_order_placement(self):
        listing = self.create_listing()

        order = place_order(self.buyer, [listing.pk])

        self.assertEqual(order.buyer, self.buyer)
        self.assertEqual(order.seller, self.seller)
        self.assertEqual(order.status, Order.Status.PENDING)

        listing.refresh_from_db()
        self.assertEqual(listing.status, Listing.Status.RESERVED)

        self.assertEqual(order.items.count(), 1)

    def test_cannot_order_own_listing(self):
        listing = self.create_listing(seller=self.buyer)

        with self.assertRaises(ValidationError):
            place_order(self.buyer, [listing.pk])

    def test_cannot_order_unavailable_listing(self):
        listing = self.create_listing()
        listing.status = Listing.Status.SOLD
        listing.save()

        with self.assertRaises(ValidationError):
            place_order(self.buyer, [listing.pk])

    def test_cannot_order_listings_from_different_sellers(self):
        listing1 = self.create_listing(seller=self.seller)
        listing2 = self.create_listing(seller=self.other_seller)

        with self.assertRaises(ValidationError):
            place_order(self.buyer, [listing1.pk, listing2.pk])

    def test_cannot_order_when_students_block_each_other(self):
        listing = self.create_listing()

        StudentBlock.objects.create(
            blocker=self.seller,
            blocked=self.buyer,
        )

        with self.assertRaises(ValidationError):
            place_order(self.buyer, [listing.pk])

    def test_unverified_buyer_cannot_place_order(self):
        listing = self.create_listing()

        unverified_buyer = User.objects.create_user(
            email='unverified@test.edu',
            password='TestPassword123!',
            university=self.university,
        )

        with self.assertRaises(ValidationError):
            place_order(unverified_buyer, [listing.pk])

    def test_empty_order_is_rejected(self):
        with self.assertRaises(ValidationError):
            place_order(self.buyer, [])

    # --------------------------------------------------
    # ORDER CONFIRMATION
    # --------------------------------------------------

    def test_seller_can_confirm_order(self):
        order, _ = self.create_order()

        confirm_order(order.pk, self.seller)

        order.refresh_from_db()

        self.assertEqual(order.status, Order.Status.CONFIRMED)
        self.assertIsNotNone(order.confirmed_at)

    def test_buyer_cannot_confirm_order(self):
        order, _ = self.create_order()

        with self.assertRaises(ValidationError):
            confirm_order(order.pk, self.buyer)

    def test_expired_order_cannot_be_confirmed(self):
        order, _ = self.create_order()

        Order.objects.filter(pk=order.pk).update(
            order_date=timezone.now() - timedelta(hours=49),
            expires_at=timezone.now() - timedelta(hours=1),
        )

        with self.assertRaises(ValidationError):
            confirm_order(order.pk, self.seller)

    # --------------------------------------------------
    # ORDER COMPLETION
    # --------------------------------------------------

    def test_buyer_can_complete_confirmed_order(self):
        order, listing = self.create_order()

        confirm_order(order.pk, self.seller)
        complete_order(order.pk, self.buyer)

        order.refresh_from_db()
        listing.refresh_from_db()

        self.assertEqual(order.status, Order.Status.COMPLETED)
        self.assertEqual(listing.status, Listing.Status.SOLD)
        self.assertIsNotNone(order.completed_at)

    def test_seller_can_complete_confirmed_order(self):
        order, listing = self.create_order()

        confirm_order(order.pk, self.seller)
        complete_order(order.pk, self.seller)

        order.refresh_from_db()
        listing.refresh_from_db()

        self.assertEqual(order.status, Order.Status.COMPLETED)
        self.assertEqual(listing.status, Listing.Status.SOLD)

    def test_non_participant_cannot_complete_order(self):
        order, _ = self.create_order()

        confirm_order(order.pk, self.seller)

        with self.assertRaises(ValidationError):
            complete_order(order.pk, self.other_seller)

    # --------------------------------------------------
    # ORDER CANCELLATION
    # --------------------------------------------------

    def test_buyer_can_cancel_pending_order(self):
        order, listing = self.create_order()

        cancel_order(order.pk, self.buyer, 'Changed my mind')

        order.refresh_from_db()
        listing.refresh_from_db()

        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(order.cancelled_by, self.buyer)
        self.assertEqual(listing.status, Listing.Status.AVAILABLE)

        self.assertFalse(
            order.items.filter(is_active=True).exists()
        )

    def test_seller_can_cancel_confirmed_order(self):
        order, listing = self.create_order()

        confirm_order(order.pk, self.seller)
        cancel_order(order.pk, self.seller, 'Unable to complete sale')

        order.refresh_from_db()
        listing.refresh_from_db()

        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertEqual(listing.status, Listing.Status.AVAILABLE)

    def test_non_participant_cannot_cancel_order(self):
        order, _ = self.create_order()

        with self.assertRaises(ValidationError):
            cancel_order(order.pk, self.other_seller)

    # --------------------------------------------------
    # ORDER EXPIRATION
    # --------------------------------------------------

    def test_expired_pending_order_is_cancelled(self):
        order, listing = self.create_order()

        Order.objects.filter(pk=order.pk).update(
            order_date=timezone.now() - timedelta(hours=49),
            expires_at=timezone.now() - timedelta(hours=1),
        )

        count = expire_pending_orders()

        order.refresh_from_db()
        listing.refresh_from_db()

        self.assertEqual(count, 1)
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertIsNone(order.cancelled_by)
        self.assertEqual(listing.status, Listing.Status.AVAILABLE)

    def test_unexpired_order_is_not_cancelled(self):
        order, listing = self.create_order()

        count = expire_pending_orders()

        order.refresh_from_db()
        listing.refresh_from_db()

        self.assertEqual(count, 0)
        self.assertEqual(order.status, Order.Status.PENDING)
        self.assertEqual(listing.status, Listing.Status.RESERVED)

    # --------------------------------------------------
    # REVIEWS AND SELLER RATINGS
    # --------------------------------------------------

    def test_buyer_can_review_completed_order(self):
        order, _ = self.create_order()

        confirm_order(order.pk, self.seller)
        complete_order(order.pk, self.buyer)

        review = create_review(
            order.pk,
            self.buyer,
            5,
            'Excellent seller!',
        )

        self.assertEqual(review.rating, 5)
        self.assertEqual(review.order, order)
        self.assertEqual(review.reviewer, self.buyer)
        self.assertEqual(review.seller, self.seller)

    def test_cannot_review_incomplete_order(self):
        order, _ = self.create_order()

        with self.assertRaises(ValidationError):
            create_review(order.pk, self.buyer, 5)

    def test_seller_cannot_review_own_order(self):
        order, _ = self.create_order()

        confirm_order(order.pk, self.seller)
        complete_order(order.pk, self.buyer)

        with self.assertRaises(ValidationError):
            create_review(order.pk, self.seller, 5)

    def test_cannot_review_same_order_twice(self):
        order, _ = self.create_order()

        confirm_order(order.pk, self.seller)
        complete_order(order.pk, self.buyer)

        create_review(order.pk, self.buyer, 5)

        with self.assertRaises(ValidationError):
            create_review(order.pk, self.buyer, 4)

    def test_seller_rating_is_calculated_correctly(self):
        order, _ = self.create_order()

        confirm_order(order.pk, self.seller)
        complete_order(order.pk, self.buyer)

        create_review(order.pk, self.buyer, 5)

        rating = get_seller_rating(self.seller)

        self.assertEqual(rating['review_count'], 1)
        self.assertEqual(rating['average_rating'], 5.0)