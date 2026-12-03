// SPDX-License-Identifier: MIT
pragma solidity ^0.8.30;

import "./LoyaltyToken.sol";

contract LoyaltyProgram {
    address public immutable owner;
    LoyaltyToken public immutable token;
    uint256 public constant REWARD_BPS = 500;
    uint256 public constant MAX_PURCHASE_KOPEKS = 20_000_000;
    mapping(address => bool) public stores;
    mapping(bytes32 => bool) public rewardedPurchases;
    mapping(bytes32 => bool) public redeemedOrders;
    uint256 public totalIssued;
    uint256 public totalRedeemed;

    event StoreStatusChanged(address indexed store, bool enabled);
    event Rewarded(address indexed store, address indexed customer,
        bytes32 indexed purchaseId, uint256 amountKopeks, uint256 points);
    event Redeemed(address indexed store, address indexed customer,
        bytes32 indexed orderId, uint256 points, uint256 discountKopeks);

    constructor() {
        owner = msg.sender;
        token = new LoyaltyToken(address(this));
    }

    function setStore(address store, bool enabled) external {
        require(msg.sender == owner, "Owner only");
        require(store != address(0), "Zero store");
        stores[store] = enabled;
        emit StoreStatusChanged(store, enabled);
    }

    function purchaseKey(address store, bytes32 purchaseId) public pure returns (bytes32) {
        return keccak256(abi.encode(store, purchaseId));
    }

    function redemptionKey(address customer, address store, bytes32 orderId)
        public pure returns (bytes32) {
        return keccak256(abi.encode(customer, store, orderId));
    }

    function reward(address customer, bytes32 purchaseId, uint256 amountKopeks) external {
        require(stores[msg.sender], "Store disabled");
        require(customer != address(0), "Zero customer");
        require(purchaseId != bytes32(0), "Empty purchase ID");
        require(amountKopeks > 0 && amountKopeks <= MAX_PURCHASE_KOPEKS,
            "Invalid purchase amount");
        uint256 points = amountKopeks * REWARD_BPS / 10_000 / 100;
        require(points > 0, "Purchase too small");
        bytes32 key = purchaseKey(msg.sender, purchaseId);
        require(!rewardedPurchases[key], "Purchase already rewarded");
        rewardedPurchases[key] = true;
        totalIssued += points;
        token.mint(customer, points);
        emit Rewarded(msg.sender, customer, purchaseId, amountKopeks, points);
    }

    function redeem(address store, bytes32 orderId, uint256 points) external {
        require(stores[store], "Store disabled");
        require(orderId != bytes32(0), "Empty order ID");
        require(points > 0, "Invalid points");
        bytes32 key = redemptionKey(msg.sender, store, orderId);
        require(!redeemedOrders[key], "Order already redeemed");
        redeemedOrders[key] = true;
        totalRedeemed += points;
        token.burnApproved(msg.sender, points);
        emit Redeemed(store, msg.sender, orderId, points, points * 100);
    }
}
